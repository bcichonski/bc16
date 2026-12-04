#!/usr/bin/env python3
"""Variable access offsets per program, and the choice of the short-form entry set (#214, D2).

Usage: python3 docs/analysis/07-measurements/varaccess.py [ROOT] [--max-entries N] [--max-fill F]
       (ROOT defaults to the repo root; N defaults to 8, F is a fraction, default 0.80)

Needs a built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc): it reads the
generated src/bdos/*.obj.basm and src/build/asm/*.obj.basm, and src/bc/runtime.o for the sizes of the shared
stackvar8 routines. Exits 1 with a message when no generated .basm is found.

Programs are the ones scripts/code_size.py discovers (bdos/* from src/bdos, bcc64/* as build/asm). A program's
modules are its own .obj.basm plus the modules its source #include X.b or #link X (transitively), each found in
the program's folder or the bdos / build/asm folders. A module is counted once per program that links it.
Only compiler output counts: the hand-written assembly modules (*a.basm, the compiler cannot shorten them) are left
out of the histogram and of the choice; the script reports how many accesses they hold.

Two forms are recognised per access (variable offset in a, read or write by variant gt16, gt8, st16, st8):
  long   `mov a, 0xNN` (or `xor a` for 0) directly followed by `cal :stackvar8<variant>`;
         bit 7 set = negative, magnitude = bits 0-6;
  short  `cal :v<g16|g8|s16|s8>_<k>` with k decimal, `m<n>` for negative (vg16_m3, vs8_0).

Set choice (D2), per variant: one contiguous offset range [lo, hi] in -127..127 maximising the total net saving
over all programs. An entry (variant, k) used u times in a program saves 2 bytes per use and costs its entry size
once per program: 2 + the full shared routine size with its ret (the entry is `mov a, k`, or the 2-byte `xor a` for
k = 0, then an inlined copy of the whole routine, which ends in its own ret). The routine sizes come from runtime.o.
Ties: smaller range, then lower lo. Uses count both forms.
Cap (D2, A3): the BDOS.SYS link must fill every table of BLINK (BL_MODS, BL_SECS, BL_SYMS, BL_LABS, BL_REFS,
BL_NAMES of src/bcc64/blink.h) to at most 80 % (owner; --max-fill F sets another threshold, e.g. 0.85), and --max-entries N (default 8, owner)
caps the entry count. Over a cap, the edge offset
with the smallest marginal saving is dropped until within it.

BLINK tables (the method of docs/06 "The BDOS.SYS link and the tables"): the counts of blink.py's Link for
src/bdos/bdos times the entry sizes of blink.h: 40 B per module, 10 B per section, 2 B per EXTRN symbol of each
module, 3 B per local label slot (highest label + 1 per module), 2 B per reference (distinct fix target per section)
plus 6 B per relative fix to another section (BL_REFS, shared), and BL_N_NAME + length + 1 B per distinct name. BLINK
reads every runtime section, used or not, so each entry costs a section and its name in every link; in the compiler
modules each section references its entries instead of the shared routine (and each module names them as EXTRNs).
The fill of a candidate set is modelled from the built objects: the compiler modules' accesses are re-mapped per
section (an access in the set targets its entry, any other the shared routine), the runtime's entry sections are
replaced by the candidate's. The report shows the measured fill of the current build next to the model for the
current table, so the model can be checked.

The predicted saving ignores the shared routine staying in the 5-byte form, and that the routine is only
linked into a program that uses the long form (second order).
"""
import collections
import importlib.util
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
VARIANTS = ('gt16', 'gt8', 'st16', 'st8')
SHORT_VARIANT = {'g16': 'gt16', 'g8': 'gt8', 's16': 'st16', 's8': 'st8'}
NAMED = {'bdos/bdos': 'BDOS.SYS', 'bcc64/blink': 'BLINK', 'bcc64/basm': 'BASM', 'bcc64/basm2': 'BASM2',
         'bdos/texted': 'texted'}
MAX_ENTRIES = 8          # default entry-count cap (owner, A6); --max-entries
FILL_CAP = 0.80          # default share of each BLINK table, the BDOS.SYS link (D2, A3); --max-fill
ENTRY = re.compile(r'^v(g16|g8|s16|s8)_(m?)(\d+)$')
PREFIX = {'gt16': 'vg16', 'gt8': 'vg8', 'st16': 'vs16', 'st8': 'vs8'}
TABLES = ('BL_MODS', 'BL_SECS', 'BL_SYMS', 'BL_LABS', 'BL_REFS', 'BL_NAMES')
RANGE = range(-127, 128)
MOV = re.compile(r'^mov a, 0x([0-9a-fA-F]{2})$')
XOR = re.compile(r'^xor a$')
LONG = re.compile(r'^cal :stackvar8(gt16|gt8|st16|st8)$')
SHORT = re.compile(r'^cal :v(g16|g8|s16|s8)_(m?)(\d+)$')
INCLUDE = re.compile(r'^\s*#(?:include\s+(\w+)\.b|link\s+(\w+))\s*$', re.M)


def decode(enc):
    return -(enc & 0x7f) if enc & 0x80 else enc & 0x7f


def scan(path):
    """Counter of (variant, offset, 'long' | 'short') for one .obj.basm."""
    counts = collections.Counter()
    pending = None
    with open(path, encoding='latin-1') as handle:
        for raw in handle:
            code = raw.split(';', 1)[0].strip()
            if not code:
                continue
            m = MOV.match(code)
            if m:
                pending = decode(int(m.group(1), 16))
                continue
            if XOR.match(code):
                pending = 0
                continue
            m = LONG.match(code)
            if m and pending is not None:
                counts[(m.group(1), pending, 'long')] += 1
            else:
                m = SHORT.match(code)
                if m:
                    off = -int(m.group(3)) if m.group(2) else int(m.group(3))
                    counts[(SHORT_VARIANT[m.group(1)], off, 'short')] += 1
            pending = None
    return counts


def find(name, dirs, exts):
    for folder in dirs:
        for ext in exts:
            path = os.path.join(folder, name + ext)
            if os.path.isfile(path):
                return path
    return None


def closure(stem, src_dirs, gen_dirs):
    """(compiler .obj.basm files of the program stem and of its modules, hand-written .basm files it links)."""
    files, handwritten, seen, queue = [], [], set(), [stem]
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        obj = find(name, gen_dirs, ('.obj.basm',))
        if obj is None:
            hand = find(name, gen_dirs, ('.basm',))
            if hand is not None:
                handwritten.append(hand)
            continue
        files.append(obj)
        source = find(name, src_dirs, ('.b',))
        if source is None:
            continue
        with open(source, encoding='latin-1') as handle:
            for m in INCLUDE.finditer(handle.read()):
                queue.append(m.group(1) or m.group(2))
    return files, handwritten


def load_discover(root):
    path = os.path.join(root, 'scripts', 'code_size.py')
    if not os.path.isfile(path):
        sys.exit('varaccess: %s not found (the root must be the repo root)' % path)
    spec = importlib.util.spec_from_file_location('code_size', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.discover(root)


def stackvar_bodies(root):
    """Bytes of each stackvar8 routine including its trailing ret (an entry inlines the whole routine)."""
    obj = os.path.join(root, 'src', 'bc', 'runtime.o')
    tool = os.path.join(root, 'src', 'bc81asmc', 'bc81asmc.py')
    if not os.path.isfile(obj):
        sys.exit('varaccess: %s is missing (build first)' % obj)
    run = subprocess.run([sys.executable, tool, '--dump', obj], capture_output=True, text=True)
    if run.returncode != 0:
        sys.exit('varaccess: bc81asmc --dump failed:\n' + run.stderr)
    sections, cur = {}, None
    for line in run.stdout.splitlines():
        m = re.search(r"SECTSTAT '(\w+)'", line)
        if m:
            cur = m.group(1)
            sections.setdefault(cur, [])
            continue
        m = re.search(r'CODE .*bytes: ([0-9a-fA-F ]+)$', line.strip())
        if m and cur is not None:
            sections[cur].extend(int(x, 16) for x in m.group(1).split())
    bodies = {}
    for v in VARIANTS:
        data = sections.get('stackvar8' + v)
        if not data or data[-1] != 0xb0:
            sys.exit('varaccess: no stackvar8%s routine ending in ret in runtime.o' % v)
        bodies[v] = len(data)
    return bodies


def entry_name(v, k):
    return '%s_%s%d' % (PREFIX[v], 'm' if k < 0 else '', abs(k))


def scan_sections(path):
    """{section name: set of (variant, offset)} of the variable accesses of one .obj.basm (both forms)."""
    out, cur, pending = {}, None, None
    with open(path, encoding='latin-1') as handle:
        for raw in handle:
            code = raw.split(';', 1)[0].strip()
            if code.startswith('.sect '):
                cur = code.split()[1]
                out.setdefault(cur, set())
                pending = None
                continue
            if not code:
                continue
            m = MOV.match(code)
            if m:
                pending = decode(int(m.group(1), 16))
                continue
            if XOR.match(code):
                pending = 0
                continue
            m = LONG.match(code)
            if m and pending is not None and cur is not None:
                out[cur].add((m.group(1), pending))
            else:
                m = SHORT.match(code)
                if m and cur is not None:
                    off = -int(m.group(3)) if m.group(2) else int(m.group(3))
                    out[cur].add((SHORT_VARIANT[m.group(1)], off))
            pending = None
    return out


def blink_capacities(root):
    """Bytes of each BLINK table and the fixed part of a name entry, from src/bcc64/blink.h."""
    path = os.path.join(root, 'src', 'bcc64', 'blink.h')
    d = {}
    with open(path, encoding='latin-1') as handle:
        for line in handle:
            m = re.match(r'#define\s+(\w+)\s+(0x[0-9a-fA-F]+|\d+)', line)
            if m:
                d[m.group(1)] = int(m.group(2), 0)
    caps = {'BL_MODS': d['BL_MLEN'] * d['BL_MAXMOD'], 'BL_SECS': d['BL_SLEN'] * d['BL_MAXSEC'],
            'BL_SYMS': d['BL_SYMSEND'] - d['BL_SYMS'], 'BL_LABS': d['BL_LABSEND'] - d['BL_LABS'],
            'BL_REFS': d['BL_REFSEND'] - d['BL_REFS'], 'BL_NAMES': d['BL_NAMESEND'] - d['BL_NAMES']}
    return caps, d['BL_MLEN'], d['BL_SLEN'], d['BL_N_NAME'] + 1


class BdosLink:
    """The BLINK table use of the BDOS.SYS link, measured and modelled for a candidate entry set."""

    def __init__(self, root):
        src = os.path.join(root, 'src')
        if src not in sys.path:
            sys.path.insert(0, src)
        import blink
        import bof
        self.caps, self.mlen, self.slen, self.nfix = blink_capacities(root)
        link = blink.link_layout(os.path.join(src, 'bdos', 'bdos'))
        if link.errors or not link.modules:
            sys.exit('varaccess: blink.py cannot link src/bdos/bdos: %s' % '; '.join(link.errors))
        self.link = link
        self.measured = self._measure(blink, bof)
        # the model: constant parts and the compiler modules' accesses per section
        self.modules = len(link.modules)
        self.labels = self.measured['labels']
        self.rel = self.measured['rel']
        self.base_sections = 0
        self.base_refs = 0
        self.base_syms = 0
        self.base_names = set()
        self.compiled = []          # per compiler module: [set of accesses per section], base EXTRN names
        self.routine_refs = {}      # variant -> references of the shared routine's body
        for m in link.modules:
            for sec in m.sections:
                if m.name == 'RUNTIME' and ENTRY.match(sec.name):
                    continue
                self.base_sections += 1
                if m.name == 'RUNTIME' and sec.name.startswith('stackvar8'):
                    self.routine_refs[sec.name[len('stackvar8'):]] = len(sec.refs)
            for sec in m.sections:
                for name, _ in sec.globals:
                    if not ENTRY.match(name):
                        self.base_names.add(name)
            self.base_names.update(n for n, _ in m.absolutes)
            self.base_names.update(n for n in m.symbols if not ENTRY.match(n))
            obj = os.path.splitext(m.path)[0] + '.obj.basm'
            if m.name != 'RUNTIME' and os.path.isfile(obj):
                per = scan_sections(obj)
                secs = []
                for sec in m.sections:
                    keep = [t for t in sec.refs if not self._var_target(m, t)]
                    self.base_refs += len(keep)
                    secs.append(per.get(sec.name, set()))
                self.base_syms += sum(1 for n in m.symbols if not self._var_name(n))
                self.compiled.append(secs)
            else:
                if m.name == 'RUNTIME':
                    self.base_refs += sum(len(s.refs) for s in m.sections if not ENTRY.match(s.name))
                else:
                    self.base_refs += sum(len(s.refs) for s in m.sections)
                self.base_syms += len(m.symbols)
        self.base_names.update(('F_main', '__end', '__heap'))

    @staticmethod
    def _var_name(name):
        return bool(ENTRY.match(name)) or bool(re.match(r'^stackvar8(gt16|gt8|st16|st8)$', name))

    def _var_target(self, module, target):
        import bof
        if target & bof.LOCAL_LABEL_FLAG or target >= len(module.symbols):
            return False
        return self._var_name(module.symbols[target])

    def _measure(self, blink, bof):
        link = self.link
        secs = [s for m in link.modules for s in m.sections]
        rel = 0
        for s in secs:
            for chunk in s.chunks:
                for fix in chunk.fixes:
                    if fix.kind in (bof.FIX_REL15, bof.FIX_REL7):
                        dest, _ = blink._target_section(link, s.module, fix.target)
                        if dest is not s:
                            rel += 1
        names = set(('F_main', '__end', '__heap'))
        for m in link.modules:
            names.update(m.symbols)
            names.update(n for n, _ in m.absolutes)
            for s in m.sections:
                names.update(n for n, _ in s.globals)
        return {'modules': len(link.modules), 'sections': len(secs),
                'symbols': sum(len(m.symbols) for m in link.modules),
                'labels': sum(max(m.labels) + 1 if m.labels else 0 for m in link.modules),
                'refs': sum(len(s.refs) for s in secs), 'rel': rel,
                'names': len(names), 'name_bytes': sum(self.nfix + len(n) for n in names)}

    def model(self, chosen):
        """Counts of the BDOS.SYS link when the runtime holds the entries of `chosen` ({variant: (lo, hi) | None})."""
        def target(v, k):
            r = chosen.get(v)
            if r is not None and r[0] <= k <= r[1]:
                return entry_name(v, k)
            return 'stackvar8' + v
        entries = [(v, k) for v, r in chosen.items() if r for k in range(r[0], r[1] + 1)]
        refs = self.base_refs + sum(self.routine_refs[v] for v, _ in entries)
        syms = self.base_syms
        for secs in self.compiled:
            used = set()
            for accesses in secs:
                t = {target(v, k) for v, k in accesses}
                refs += len(t)
                used |= t
            syms += len(used)
        names = self.base_names | {entry_name(v, k) for v, k in entries}
        return {'modules': self.modules, 'sections': self.base_sections + len(entries), 'symbols': syms,
                'labels': self.labels, 'refs': refs, 'rel': self.rel, 'names': len(names),
                'name_bytes': sum(self.nfix + len(n) for n in names)}

    def fill(self, counts):
        """{table: (used bytes, capacity, per cent)}."""
        used = {'BL_MODS': counts['modules'] * self.mlen, 'BL_SECS': counts['sections'] * self.slen,
                'BL_SYMS': counts['symbols'] * 2, 'BL_LABS': counts['labels'] * 3,
                'BL_REFS': counts['refs'] * 2 + counts['rel'] * 6, 'BL_NAMES': counts['name_bytes']}
        return {t: (used[t], self.caps[t], 100.0 * used[t] / self.caps[t]) for t in TABLES}

    def fits(self, chosen, max_fill=FILL_CAP):
        return all(pct <= 100.0 * max_fill + 1e-9 for _, _, pct in self.fill(self.model(chosen)).values())


def fill_rows(bl, counts):
    what = {'BL_MODS': '%d modules' % counts['modules'], 'BL_SECS': '%d sections' % counts['sections'],
            'BL_SYMS': '%d symbols' % counts['symbols'], 'BL_LABS': '%d labels' % counts['labels'],
            'BL_REFS': '%d references, %d relative fixes' % (counts['refs'], counts['rel']),
            'BL_NAMES': '%d names' % counts['names']}
    rows = []
    for t, (used, cap, pct) in bl.fill(counts).items():
        rows.append('| `%s` | %d (%s) | %d | %.0f %% |' % (t, used, what[t], cap, pct))
    return rows


def current_set(root):
    """{variant: (lo, hi) | None} of the entries in src/bc/runtime.basm (contiguous ranges, as D2 makes them)."""
    found = {v: [] for v in VARIANTS}
    with open(os.path.join(root, 'src', 'bc', 'runtime.basm'), encoding='latin-1') as handle:
        for line in handle:
            parts = line.split()
            if len(parts) == 2 and parts[0] == '.sect':
                m = ENTRY.match(parts[1])
                if m:
                    off = -int(m.group(3)) if m.group(2) else int(m.group(3))
                    found[SHORT_VARIANT[m.group(1)]].append(off)
    return {v: (min(ks), max(ks)) if ks else None for v, ks in found.items()}


def best_range(gain):
    """Contiguous [lo, hi] with the largest sum of gain; ties: shorter, then lower lo. None when no gain > 0."""
    best = None
    for lo in RANGE:
        total = 0
        for hi in range(lo, 128):
            total += gain[hi]
            if total > 0:
                key = (-total, hi - lo + 1, lo)
                if best is None or key < best[0]:
                    best = (key, (lo, hi))
    return best[1] if best else None


def main():
    args = sys.argv[1:]
    max_entries = MAX_ENTRIES
    max_fill = FILL_CAP
    if '--max-fill' in args:
        i = args.index('--max-fill')
        try:
            max_fill = float(args[i + 1])
        except (IndexError, ValueError):
            sys.exit('varaccess: --max-fill needs a fraction such as 0.85')
        if not 0 < max_fill <= 1:
            sys.exit('varaccess: --max-fill must be in (0, 1]')
        del args[i:i + 2]
    if '--max-entries' in args:
        i = args.index('--max-entries')
        try:
            max_entries = int(args[i + 1])
        except (IndexError, ValueError):
            sys.exit('varaccess: --max-entries needs a number')
        del args[i:i + 2]
    root = os.path.abspath(args[0]) if args else DEFAULT_ROOT
    bdos_dir = os.path.join(root, 'src', 'bdos')
    asm_dir = os.path.join(root, 'src', 'build', 'asm')
    bcc_dir = os.path.join(root, 'src', 'bcc64')
    programs = {}
    handwritten = set()
    for pid in load_discover(root):
        prefix, stem = pid.split('/', 1)
        if prefix == 'bdos':
            src_dirs, gen_dirs = [bdos_dir], [bdos_dir, asm_dir]
        elif prefix == 'bcc64':
            src_dirs, gen_dirs = [bcc_dir, bdos_dir], [asm_dir, bdos_dir]
        else:
            continue
        if not os.path.isfile(os.path.join(gen_dirs[0], stem + '.obj.basm')) and \
                not os.path.isfile(os.path.join(asm_dir, stem + '.obj.basm')):
            continue
        files, hand = closure(stem, src_dirs, gen_dirs)
        if files:
            programs[pid] = files
            handwritten.update(hand)
    if not programs:
        sys.exit('varaccess: no generated .basm files found under %s (build first: cd src && ./buildos && '
                 './buildtools && ./buildapps && ./buildasm && ./makedisc)' % root)

    cache = {}
    per_program = {}
    for pid, files in programs.items():
        total = collections.Counter()
        for path in set(files):
            if path not in cache:
                cache[path] = scan(path)
            total.update(cache[path])
        per_program[pid] = total
    distinct = set(f for files in programs.values() for f in files)
    everything = collections.Counter()
    for path in distinct:
        everything.update(cache[path] if path in cache else scan(path))

    bodies = stackvar_bodies(root)

    def cost(v, k):
        return 2 + bodies[v]

    uses = {v: collections.Counter() for v in VARIANTS}
    touch = {v: collections.Counter() for v in VARIANTS}
    for pid, total in per_program.items():
        per = collections.Counter()
        for (v, k, _), n in total.items():
            per[(v, k)] += n
        for (v, k), n in per.items():
            uses[v][k] += n
            touch[v][k] += 1
    gain = {v: {k: 2 * uses[v][k] - cost(v, k) * touch[v][k] for k in RANGE} for v in VARIANTS}
    chosen = {v: best_range(gain[v]) for v in VARIANTS}

    def entries():
        return sum(hi - lo + 1 for r in chosen.values() if r for lo, hi in [r])

    bl = BdosLink(root)
    uncapped = entries()

    def over():
        return (max_entries is not None and entries() > max_entries) or not bl.fits(chosen, max_fill)

    while over() and entries() > 0:
        cands = []
        for i, v in enumerate(VARIANTS):
            r = chosen[v]
            if r is None:
                continue
            lo, hi = r
            cands.append((gain[v][lo], i, 0, 'lo'))
            if hi != lo:
                cands.append((gain[v][hi], i, 1, 'hi'))
        _, i, _, edge = min(cands)
        v = VARIANTS[i]
        lo, hi = chosen[v]
        if lo == hi:
            chosen[v] = None
        elif edge == 'lo':
            chosen[v] = (lo + 1, hi)
        else:
            chosen[v] = (lo, hi - 1)

    def in_range(v, k):
        r = chosen[v]
        return r is not None and r[0] <= k <= r[1]

    out = []
    w = out.append
    w('# Variable access histogram and the short-form entry set (#214)')
    w('')
    w('Measured by `docs/analysis/07-measurements/varaccess.py` on the current build. Re-run after a build: '
      '`python3 docs/analysis/07-measurements/varaccess.py` (repo root as the optional argument).')
    w('')
    w('Programs measured (%d): %s' % (len(programs), ', '.join(
        NAMED.get(pid, pid) for pid in sorted(programs))))
    w('')
    w('## Shared routine sizes and entry cost')
    w('')
    w('An entry is `mov a, k` (`xor a` for 0, also 2 bytes) plus a full copy of the shared routine, its ret '
      'included (the entry returns to the caller).')
    w('')
    w('| variant | routine bytes (with ret) | entry cost (2 + routine) | saving per use |')
    w('|---|---|---|---|')
    for v in VARIANTS:
        w('| %s | %d | %d | 2 |' % (v, bodies[v], cost(v, 1)))
    w('')
    hw_total = collections.Counter()
    for path in sorted(handwritten):
        if path not in cache:
            cache[path] = scan(path)
        hw_total.update(cache[path])
    w('Excluded hand-written modules (%d files, not compiler output): %d accesses (long %d, short %d). '
      'Files: %s.' % (len(handwritten), sum(hw_total.values()),
                      sum(n for (_, _, f), n in hw_total.items() if f == 'long'),
                      sum(n for (_, _, f), n in hw_total.items() if f == 'short'),
                      ', '.join(os.path.basename(p) for p in sorted(handwritten)) or 'none'))
    w('')
    w('## Histogram: offset to accesses')
    w('')
    w('"all" counts every generated program module once (long and short forms separate); the named columns are '
      'the uses of that program (long + short).')
    w('')
    named = [pid for pid in NAMED if pid in per_program]
    for v in VARIANTS:
        w('### stackvar8%s' % v)
        w('')
        cols = ['all long', 'all short'] + [NAMED[pid] for pid in NAMED]
        w('| offset | ' + ' | '.join(cols) + ' |')
        w('|' + '---|' * (len(cols) + 1))
        offsets = sorted({k for (vv, k, _) in everything if vv == v})
        for k in offsets:
            row = [str(everything[(v, k, 'long')]), str(everything[(v, k, 'short')])]
            for pid in NAMED:
                if pid in per_program:
                    t = per_program[pid]
                    row.append(str(t[(v, k, 'long')] + t[(v, k, 'short')]))
                else:
                    row.append('-')
            w('| %d | %s |' % (k, ' | '.join(row)))
        w('')
        w('Totals: long %d, short %d.' % (
            sum(n for (vv, _, f), n in everything.items() if vv == v and f == 'long'),
            sum(n for (vv, _, f), n in everything.items() if vv == v and f == 'short')))
        w('')
    w('## D2 choice')
    w('')
    w('| variant | range | entries | predicted net saving (bytes) |')
    w('|---|---|---|---|')
    total_save = 0
    total_entries = 0
    for v in VARIANTS:
        r = chosen[v]
        if r is None:
            w('| %s | none | 0 | 0 |' % v)
            continue
        s = sum(gain[v][k] for k in range(r[0], r[1] + 1))
        total_save += s
        total_entries += r[1] - r[0] + 1
        w('| %s | [%d, %d] | %d | %d |' % (v, r[0], r[1], r[1] - r[0] + 1, s))
    w('')
    w('Total entries: %d (uncapped choice %d; caps: BLINK tables at %g %% for the BDOS.SYS link%s). '
      'Predicted total net saving: %d bytes.' % (
          total_entries, uncapped, round(100 * max_fill, 2),
          '' if max_entries is None else ', --max-entries %d' % max_entries, total_save))
    w('')
    w('## BLINK tables of the BDOS.SYS link')
    w('')
    cur = current_set(root)
    w('Measured on the current build (runtime entries: %s):' % (', '.join(
        '%s [%d, %d]' % (v, r[0], r[1]) for v, r in cur.items() if r) or 'none'))
    w('')
    w('| Table | Used (bytes) | Capacity (bytes) | Fill |')
    w('|---|---|---|---|')
    for row in fill_rows(bl, bl.measured):
        w(row)
    w('')
    w('Model of the current build\'s entry set (checks the model against the measurement):')
    w('')
    w('| Table | Used (bytes) | Capacity (bytes) | Fill |')
    w('|---|---|---|---|')
    for row in fill_rows(bl, bl.model(cur)):
        w(row)
    w('')
    w('Model of the D2 choice above:')
    w('')
    w('| Table | Used (bytes) | Capacity (bytes) | Fill |')
    w('|---|---|---|---|')
    for row in fill_rows(bl, bl.model(chosen)):
        w(row)
    w('')
    w('Predicted saving per named program (bytes):')
    w('')
    w('| program | ' + ' | '.join(VARIANTS) + ' | total |')
    w('|---|' + '---|' * (len(VARIANTS) + 1))
    for pid in named:
        t = per_program[pid]
        per = collections.Counter()
        for (v, k, _), n in t.items():
            per[(v, k)] += n
        cells, tot = [], 0
        for v in VARIANTS:
            s = 0
            if chosen[v] is not None:
                for k in range(chosen[v][0], chosen[v][1] + 1):
                    if per[(v, k)] >= 1:
                        s += 2 * per[(v, k)] - cost(v, k)
            cells.append(str(s))
            tot += s
        w('| %s | %s | %d |' % (NAMED[pid], ' | '.join(cells), tot))
    w('')
    w('Note: the saving assumes each program links an entry only when it uses it, and ignores the shared routine '
      'staying in the long-form runtime (second order, see the script docstring).')
    print('\n'.join(out))


if __name__ == '__main__':
    main()
