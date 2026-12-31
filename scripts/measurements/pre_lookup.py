#!/usr/bin/env python3
"""Measure PRE lookup in BCC and BASM on a built bc128 tree (#249).

Usage: python3 scripts/measurements/pre_lookup.py [--root PATH] [--workload NAME] ...
Repeat --workload to select sources (default: all five). PATH defaults to this repo.
Sessions use temporary copies of the corpus test discs. BCC reads TextEd sources
and headers from work.bdd. BASM reads the raw .BAS from utils.bdd and includes
the header from basm.bdd on A. Net guest instructions and native seconds are the
plain command session minus boot-and-exit on the same discs.
Load is the one-minute host load average at the start of the command.
The BCC sessions type `-s` (this pass only, no chain to the next pass); the BASM sessions type no switch.

A separate stepped run counts F_pre_lookup from entry through return, including
callees: the table walk and name comparisons on master, hashing, chain traversal
and comparison after the change. Filing a new define on its chain in pre_define
counts only towards net instructions. The share is lookup instructions / net.
An unfinished session or missing symbol fails the whole report (exit 1, no table).
"""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

if __name__ == '__main__':
    sys.dont_write_bytecode = True  # including imports from the measured tree

import baseline
from baseline import BaselineError, check_session, format_int

MACHINE = 'bc128'  # the built discs need it (#307)
WORKLOADS = {'helloworld': 'bcc', 'ls': 'bcc', 'texted': 'bcc', 'bdioa': 'basm', 'bdosha': 'basm'}


def address(map_text, symbol):
    for line in map_text.splitlines():
        fields = line.split()
        if fields[1:] == ['label', symbol]:
            return int(fields[0], 16)
    raise BaselineError('missing map symbol: %s' % symbol)


class LookupCounter:
    """Observe PC and SS:SI before each instruction. CAL grows the stack down."""

    def __init__(self, main, lookup):
        self.main = main
        self.lookup = lookup
        self.started = False
        self.entry_sp = None
        self.calls = 0
        self.instructions = 0

    def step(self, pc, sp):
        if not self.started:
            self.started = pc == self.main
            return
        # The first instruction with the call frame popped belongs to the caller.
        if self.entry_sp is not None and sp > self.entry_sp:
            self.entry_sp = None
        if self.entry_sp is None and pc == self.lookup:
            self.entry_sp = sp
            self.calls += 1
        if self.entry_sp is not None:
            self.instructions += 1

    def check(self):
        if not self.calls or self.entry_sp is not None:
            raise BaselineError('missing or unfinished F_pre_lookup call')


def discs(m, name):
    """Prepare the source disc and return A, B, the command argument and expected output."""
    lib = m.lib
    if WORKLOADS[name] == 'bcc':
        stem = 'hello' if name == 'helloworld' else name
        sources = {stem + '.b': lib.read_source(name + '.b')}
        for header in lib.HEADERS:
            sources[header] = lib.read_source(header)
        files = {key.upper(): m.ftool_text.encode_text(data)[0] for key, data in sources.items()}
        return m.bcc_disk, m.with_files(files, lib.ATTR_RW), stem, stem.upper() + '.TOK'

    disk = m.fresh('work.bdd')
    shutil.copyfile(m.h.UTILS_DISK, disk)
    m.h.disc_put(disk, name.upper() + '.BAS', lib.read_source(name + '.basm'))
    return os.path.join(m.h.SRC, 'basm.bdd'), disk, name, name.upper() + '.BAI'


def typed_keys(name, stem):
    """The keys of one measured session: the tool, the source name and `-s` for the BCC workloads, then exit."""
    tool = WORKLOADS[name]
    switch = ' -s' if tool == 'bcc' else ''
    return ('%s b:%s%s\nexit\n' % (tool, stem, switch)).encode('ascii')


def load_average():
    try:
        return '%.2f' % os.getloadavg()[0]
    except (AttributeError, OSError):
        return 'n/a'


def measure(m, name, counter):
    from bc64.bc818x_cpu import Bc818x

    tool = WORKLOADS[name]
    a, b, stem, output = discs(m, name)
    boot = m.run(a, b, b'exit\n', baseline.BOOT_LIMIT)
    check_session(name + ' boot', boot, markers=(b'A>',), end=baseline.END_HALT)
    keys = typed_keys(name, stem)

    def command():
        result = m.run(a, b, keys, baseline.TEXTED_LIMIT)
        check_session(name, result, markers=(b'A>',), files=(output,), ok_count=int(tool == 'bcc'),
                      end=baseline.END_HALT)
        return result

    load = load_average()
    plain = command()
    # Observe only the replay, keeping the same boot, disc copies and stop rules.
    execute = Bc818x.run_next_opcode

    def step(cpu):
        counter.step(cpu.pc.get(), cpu.get_addr(cpu.SI))
        return execute(cpu)

    with patch.object(Bc818x, 'run_next_opcode', step):
        command()
    counter.check()
    return (name, baseline.share(plain, boot), counter.instructions, counter.calls, plain.seconds - boot.seconds, load)


def format_report(sizes, rows):
    lines = ['Profile `%s`. ' % MACHINE + 'Linked sizes in bytes: ' +
             ', '.join('`%s.PRG` %s' % (tool.upper(), format_int(size)) for tool, size in sizes.items()) + '.', '',
             '| Workload | Net instructions | Lookup instructions | Share | Lookups | Native seconds (net) | Load (1 min) |',
             '| :--- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for name, net, lookup, calls, seconds, load in rows:
        lines.append('| `%s` `%s` | %s | %s | %.2f%% | %s | %.2f | %s |' %
                     (WORKLOADS[name], name, format_int(net), format_int(lookup), 100 * lookup / net,
                      format_int(calls), seconds, load))
    return '\n'.join(lines)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--root', type=Path, default=Path(baseline.ROOT), help='built repo root')
    parser.add_argument('--workload', action='append', choices=WORKLOADS, help='source to measure (repeatable)')
    args = parser.parse_args(argv)
    src = args.root.resolve() / 'src'
    asm = src / 'build' / 'asm'
    try:
        sizes = {tool: (asm / (tool + '.prg')).stat().st_size for tool in ('bcc', 'basm')}
        rows = []
        with tempfile.TemporaryDirectory(prefix='pre_lookup_') as work, patch.object(baseline, 'SRC', str(src)):
            m = baseline.Measure(MACHINE, work)
            for name in args.workload or WORKLOADS:
                symbols = (asm / (WORKLOADS[name] + '.map')).read_text()
                counter = LookupCounter(address(symbols, 'F_main'), address(symbols, 'F_pre_lookup'))
                rows.append(measure(m, name, counter))
    except (BaselineError, OSError, ValueError) as error:
        print('pre_lookup: %s' % error, file=sys.stderr)
        return 1
    print(format_report(sizes, rows))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
