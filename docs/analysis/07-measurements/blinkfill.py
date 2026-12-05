#!/usr/bin/env python3
"""BLINK table fill per link: used bytes, capacity and per cent of each table of src/bcc64/blink.h (#207, D9).

Usage: python3 docs/analysis/07-measurements/blinkfill.py [STEM ...]
       (STEM is a link stem relative to the repo root, with or without .o; the default links
        src/bdos/bdos, src/build/asm/blink, src/build/asm/basm2 and src/build/asm/basm)

Needs the built objects (the .o of each stem and the libraries blink.py reads). The counts are those of blink.py's
link_layout for the stem; the method (entry sizes, capacities) is the one of varaccess.py's "BLINK tables" report:
40 B per module, 10 B per section, 2 B per symbol, 3 B per label, 2 B per reference plus 6 B per relative fix to
another section, and 8 B + name length per distinct name. The capacities come from blink.h.
Exits 1 when a link has errors (blink.py cannot link it).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import varaccess as va  # noqa: E402

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
DEFAULT_STEMS = ('src/bdos/bdos', 'src/build/asm/blink', 'src/build/asm/basm2', 'src/build/asm/basm')
TABLES = ('BL_MODS', 'BL_SECS', 'BL_SYMS', 'BL_LABS', 'BL_REFS', 'BL_NAMES')


def measure(root, stem):
    """(counts, fill) of one link: fill is {table: (used, capacity, per cent)}."""
    src = os.path.join(root, 'src')
    if src not in sys.path:
        sys.path.insert(0, src)
    import blink
    import bof
    path = os.path.join(root, stem)
    link = blink.link_layout(path)
    if link.errors or not link.modules:
        sys.exit('blinkfill: blink.py cannot link %s: %s' % (stem, '; '.join(link.errors) or 'no modules'))
    caps, mlen, slen, nfix = va.blink_capacities(root)
    # the BDOS.SYS measurement of varaccess.py, reused on any link: only its link and the constants are needed
    probe = object.__new__(va.BdosLink)
    probe.link, probe.caps, probe.mlen, probe.slen, probe.nfix = link, caps, mlen, slen, nfix
    counts = va.BdosLink._measure(probe, blink, bof)
    return counts, probe.fill(counts)


def what(table, counts):
    return {'BL_MODS': '%d modules' % counts['modules'], 'BL_SECS': '%d sections' % counts['sections'],
            'BL_SYMS': '%d symbols' % counts['symbols'], 'BL_LABS': '%d labels' % counts['labels'],
            'BL_REFS': '%s references, %d relative fixes' % (format(counts['refs'], ','), counts['rel']),
            'BL_NAMES': '%d names' % counts['names']}[table]


def main():
    args = sys.argv[1:]
    stems = args or list(DEFAULT_STEMS)
    root = DEFAULT_ROOT
    out = []
    total_used = {'BL_MODS': 0}
    for stem in stems:
        counts, fill = measure(root, stem.removesuffix('.o'))
        name = os.path.basename(stem)
        out.append('### %s (`%s`)' % (name.upper(), stem))
        out.append('')
        out.append('| Table | Used (bytes) | Capacity (bytes) | Fill |')
        out.append('|---|---|---|---|')
        used_sum = cap_sum = 0
        for table in TABLES:
            used, cap, pct = fill[table]
            used_sum += used
            cap_sum += cap
            out.append('| `%s` | %s (%s) | %s | %.1f %% |' % (table, format(used, ','), what(table, counts),
                                                             format(cap, ','), pct))
        out.append('| Total | %s | %s | %.1f %% |' % (format(used_sum, ','), format(cap_sum, ','),
                                                    100.0 * used_sum / cap_sum))
        out.append('')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
