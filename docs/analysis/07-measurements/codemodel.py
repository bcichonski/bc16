#!/usr/bin/env python3
"""Code model spike (#17): what would a cheaper variable access cost or save in bytes?

Usage: python3 docs/analysis/07-measurements/codemodel.py src

Needs a fully built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc),
because, like generated.py, it takes the staged sources from src/build/asm/ and the assembly modules from
src/bdos/. In a temporary folder (nothing is written into src) it compiles BDOS.SYS, BASM, BASM2, BLINK and
texted flat (python3 bc/bc.py NAME.b), assembles them with a listing (bc81asmc NAME.basm --lst NAME.lst) and
reads the listing: every variable access (`mov a, off` + `cal :stackvar8gt8/gt16/st8/st16`, and the long-offset
`stackvarget*/stackvarset*` form) is found, classified by kind (read/write x 8/16 bit) and offset class
(short positive, short negative, long) and counted for the own functions of the program and for the linked
library functions separately. SIZE ONLY (no speed, no emulator run; plan D6).

Then it projects the size of the whole program (all generated code) under four code models:
  T0  today: `mov a, off` + `cal :stackvar8*` (5 B), the runtime works out sys_stackhead +- off;
  R1  #214: `cal :sv_<kind>_<off>` entries with the offset built in (3 B) for |off| 0-7, read and write,
      8 and 16 bit, both signs (R1p: positive offsets 0-7 only); everything else stays T0;
  I1  inline, base reloaded from sys_stackhead at every access, no reserved register (G4, G16 unchanged);
  I2  inline, the frame base kept in dsdi. The cost of that is counted from the listing: a prologue load per
      function that has an access, a reload of the base after every call (cal/clr: runtime routines and B
      functions clobber dsdi, and the callee's base is what is left in it), and a save/restore of dsdi
      wherever generated code uses dsdi as an operand or address and no call follows to be reloaded after
      ('I2 eager'). 'I2 lazy' reloads only before the next access that follows a clobber (a call, a use of
      dsdi, or a label, where flows merge); it needs flow tracking in the compiler.
Long offsets (|off| >= 127, `stackvarget*/set*`) stay T0 in R1, I1 and I2 (plan: fallback = T0).

The size of every model's access sequence (and of the I2 prologue, reload and save/restore) comes from
assembling the prototype sequences with bc81asmc in the temp folder and reading the labels of the map, never
from typed-in numbers. A size depends on the offset only through its class (0, +-1, other: `add pair, imm16`
is 5 B, `inc`/`dec pair` 3 B), and the script checks that on extra offsets. The sequences are printed.
Result conventions of today's routines kept by the sequences: a read leaves the value in csci (an 8-bit read
cs = 0, ci = value), a write keeps csci, `a` and dsdi are clobbered (as today's routines do).

Sanity line: today's total of each program (the bytes of the flat build) against the latest row of
src/bc/code_size.csv (bdos/bdos, bcc64/basm, bcc64/basm2, bcc64/blink, bdos/texted: the flat builds), and the
linked prg/ row for information. The flat totals should match the csv. A different number means that the
csv row is older than the tree (the latest rows are from the commit that recorded them) or that this script
stages a program differently; the output says which rows differ and by how much. The linked prg/ image is
a few bytes smaller than the flat build (no entry glue), so it is never expected to match the flat total.

Baseline caveat: the numbers are for today's frame layout. #211 (callee owns the frame, no negative offsets)
and #212 (hoisted block locals) change the offset histogram; they are not re-measured here.
See docs/analysis/07-self-hosted-compiler.md, "Where the generated code goes".
"""
import collections
import csv
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

# program -> .b files whose functions are 'own'; every other function in the listing is a library function
PROGRAMS = {
    'bdos': ['bdos.b', 'bdio.b', 'bdioh.b', 'bdosh.b', 'bdosargs.b'],
    'basm': ['basm.b', 'rdr.b', 'pre.b', 'basmi.b'],
    'basm2': ['basm2.b', 'bofw.b', 'basmi.b'],
    'blink': ['blink.b'],
    'texted': ['texted.b'],
}
TITLES = {'bdos': 'BDOS.SYS', 'basm': 'BASM', 'basm2': 'BASM2', 'blink': 'BLINK', 'texted': 'texted'}
CSV_ID = {'bdos': 'bdos/bdos', 'basm': 'bcc64/basm', 'basm2': 'bcc64/basm2', 'blink': 'bcc64/blink',
          'texted': 'bdos/texted'}
PRG_ID = {'bdos': 'prg/bdos', 'basm': 'prg/basm', 'basm2': 'prg/basm2', 'blink': 'prg/blink', 'texted': 'prg/texted'}
KINDS = ('r8', 'r16', 'w8', 'w16')
KIND_NAME = {'r8': 'read 8', 'r16': 'read 16', 'w8': 'write 8', 'w16': 'write 16'}
KIND_ROUTINE = {'r8': 'gt8', 'r16': 'gt16', 'w8': 'st8', 'w16': 'st16'}
ROUTINE_KIND = {v: k for k, v in KIND_ROUTINE.items()}
LONG_ROUTINE_KIND = {'get8': 'r8', 'get16': 'r16', 'set8': 'w8', 'set16': 'w16'}
LINE = re.compile(r'^([0-9a-f]{4})  ((?:[0-9a-f]{2} )+)\s*(.*)$')
LABEL = re.compile(r'^\s*[0-9a-f]{4}\s+\w+:\s*$')
FUNC_DEF = re.compile(r'^(?:byte|word|void)\s+(\w+)\s*\(', re.M)
MODELS = ('T0', 'R1', 'R1p', 'I1', 'I2 eager', 'I2 lazy')
R1_MAX = 7  # R1 entries for |offset| 0..7


def read(path):
    with open(path, encoding='latin-1') as f:
        return f.read()


def run(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        sys.exit('%s failed (is the tree built?):\n%s%s' % (' '.join(cmd[1:]), r.stdout, r.stderr))


def build(src, work):
    """Copy the staged sources into work and compile + assemble the programs flat."""
    asm = os.path.join(src, 'build', 'asm')
    for pattern in ('*.b', '*.h', '*a.basm'):
        for f in glob.glob(os.path.join(asm, pattern)):
            shutil.copy(f, work)
    for f in glob.glob(os.path.join(src, 'bdos', '*a.basm')):
        shutil.copy(f, work)
    bc = os.path.abspath(os.path.join(src, 'bc', 'bc.py'))
    asmc = os.path.abspath(os.path.join(src, 'bc81asmc', 'bc81asmc.py'))
    for prog in PROGRAMS:
        run([sys.executable, bc, prog + '.b'], work)
        run([sys.executable, asmc, prog + '.basm', '--lst', prog + '.lst'], work)
    return asmc


# --------------------------------------------------------------------------------------------------------
# Prototype sequences: what each model emits for one access, assembled by bc81asmc
# --------------------------------------------------------------------------------------------------------

def adjust(pair, off):
    """Instructions adding the signed offset to a pair (shortest: nothing, inc/dec 3 B, add imm16 5 B)."""
    if off == 0:
        return []
    if off == 1:
        return ['inc ' + pair]
    if off == -1:
        return ['dec ' + pair]
    return ['add %s, 0x%04x' % (pair, off & 0xffff)]


def sequence(model, kind, off):
    """The instructions of one access of the given kind at the signed offset (short offsets)."""
    k = abs(off)
    t0 = 'mov a, 0x%02x' % (k | (0x80 if off < 0 else 0))
    if model == 'T0':
        return [t0, 'cal :stackvar8' + KIND_ROUTINE[kind]]
    if model == 'R1':
        return ['cal :sv_%s_%s%d' % (KIND_ROUTINE[kind], 'm' if off < 0 else '', k)]
    if model == 'I1':
        if kind in ('r8', 'r16'):  # csci is free: it carries the stackhead, dsdi the address
            base = ['.mv csci, :sys_stackhead', 'mov ds, #csci', 'inc csci', 'mov di, #csci']
        else:  # csci holds the value to keep: dsdi loads stackhead, a carries its high byte
            base = ['.mv dsdi, :sys_stackhead', 'mov a, #dsdi', 'inc dsdi', 'mov di, #dsdi', 'mov ds, a']
        tail = {'r8': ['mov ci, #dsdi', 'mov cs, 0x00'],
                'r16': ['mov cs, #dsdi', 'inc dsdi', 'mov ci, #dsdi'],
                'w8': ['mov #dsdi, ci'],
                'w16': ['mov #dsdi, cs', 'inc dsdi', 'mov #dsdi, ci']}[kind]
        return base + adjust('dsdi', off) + tail
    if model == 'I2':  # dsdi holds the frame base and must survive
        if kind in ('r8', 'r16'):
            if off == 0:
                addr = ['mov cs, ds', 'mov ci, di']
            else:  # csci = +-offset as a 16-bit number, then + base
                addr = ['mov cs, 0x%02x' % ((off & 0xffff) >> 8), 'mov ci, 0x%02x' % (off & 0xff), 'add csci, dsdi']
            tail = {'r8': ['mov ci, #csci', 'mov cs, 0x00'],
                    'r16': ['mov a, #csci', 'inc csci', 'mov ci, #csci', 'mov cs, a']}[kind]
            return addr + tail
        tail = {'w8': ['mov #dsdi, ci'], 'w16': ['mov #dsdi, cs', 'inc dsdi', 'mov #dsdi, ci']}[kind]
        return ['psh ds', 'psh di'] + adjust('dsdi', off) + tail + ['pop di', 'pop ds']
    raise ValueError(model)


# the sequences around the I2 base (named, assembled like the access sequences)
I2_PROLOGUE = ['.mv csci, :sys_stackhead', 'mov ds, #csci', 'inc csci', 'mov di, #csci']  # csci is free at entry
I2_RELOAD = ['.mv dsdi, :sys_stackhead', 'mov a, #dsdi', 'inc dsdi', 'mov di, #dsdi', 'mov ds, a']  # keeps csci
I2_SAVE = ['psh ds', 'psh di']
I2_RESTORE = ['pop di', 'pop ds']

# representative offsets assembled for the size lookup, and the class each offset falls into
REPS = (0, 1, -1, 2, 5, 126, -2, -5, -126)


def off_class(off):
    return off if abs(off) <= 1 else (2 if off > 0 else -2)


def assemble_prototypes(asmc, work):
    """Assemble all prototype sequences in one file and return {(model, kind, off): size, name: size}."""
    lines = ['.org 0x6000']
    names = []
    seen_entries = set()

    def add(name, instructions):
        names.append(name)
        lines.append('P_%d:' % (len(names) - 1))
        lines.extend('    ' + i for i in instructions)

    for model in ('T0', 'R1', 'I1', 'I2'):
        for kind in KINDS:
            for off in REPS:
                seq = sequence(model, kind, off)
                add((model, kind, off), seq)
                for ins in seq:
                    m = re.match(r'cal :(\w+)', ins)
                    if m:
                        seen_entries.add(m.group(1))
    add('i2_prologue', I2_PROLOGUE)
    add('i2_reload', I2_RELOAD)
    add('i2_save', I2_SAVE)
    add('i2_restore', I2_RESTORE)
    lines.append('P_end:')
    for entry in sorted(seen_entries):  # stand-ins for the runtime routines / R1 entries the sequences call
        lines.append('%s: ret' % entry)
    lines.append('sys_stackhead: .db 0x00, 0x00')
    path = os.path.join(work, 'protos.basm')
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')
    run([sys.executable, asmc, 'protos.basm', '--lst', 'protos.lst', '--map', 'protos.map'], work)
    addr = {}
    for line in read(os.path.join(work, 'protos.map')).splitlines():
        m = re.match(r'0x([0-9a-f]+) label (P_\w+)$', line)
        if m:
            addr[m.group(2)] = int(m.group(1), 16)
    sizes = {}
    for i, name in enumerate(names):
        nxt = addr['P_%d' % (i + 1)] if i + 1 < len(names) else addr['P_end']
        sizes[name] = nxt - addr['P_%d' % i]
    # a size depends on the offset class only: check every assembled offset against its class
    for model in ('T0', 'R1', 'I1', 'I2'):
        for kind in KINDS:
            by_class = collections.defaultdict(set)
            for off in REPS:
                by_class[off_class(off)].add(sizes[(model, kind, off)])
            for cls, found in by_class.items():
                if len(found) != 1:
                    sys.exit('sequence size differs inside offset class %s of %s %s: %s' % (cls, model, kind, found))
    return sizes


def model_size(sizes, model, kind, off):
    """Bytes of one short access under a model (R1 falls back to T0 outside its entry set)."""
    if model == 'R1' and abs(off) > R1_MAX:
        model = 'T0'
    if model == 'R1p':
        model = 'R1' if 0 <= off <= R1_MAX else 'T0'
    if model in ('I2 eager', 'I2 lazy'):
        model = 'I2'
    return sizes[(model, kind, off_class(off))]


# --------------------------------------------------------------------------------------------------------
# Listing census
# --------------------------------------------------------------------------------------------------------

def parse_listing(path):
    """[(function or None, events)] in listing order.

    An event is ('ins', bytes, text), ('label',) or, once grouped, ('acc', kind, off, bytes) and
    ('long', kind, bytes). Instructions outside functions are returned under the name None."""
    out = []
    cur = None
    events = []
    fname = None
    for line in read(path).splitlines():
        m = re.match(r'\s*;FUNCTION (\w+)', line)
        if m:
            out.append((fname, events))
            fname, events = m.group(1), []
            continue
        if re.match(r'\s*;END OF FUNCTION', line):
            out.append((fname, events))
            fname, events = None, []
            continue
        m = LINE.match(line)
        if m:
            n = len(m.group(2).split())
            text = m.group(3).split(';')[0].strip()
            if text:
                events.append(['ins', n, text])
            elif events and events[-1][0] == 'ins':  # continuation bytes of the instruction above
                events[-1][1] += n
            continue
        if LABEL.match(line):
            events.append(['label'])
    out.append((fname, events))
    return [(f, group(e)) for f, e in out]


def group(events):
    """Fold `mov a, off` + `cal :stackvar8*` (and the long form) into access events."""
    res = []
    for ev in events:
        if ev[0] == 'ins':
            m = re.match(r'cal :stackvar8(gt8|gt16|st8|st16)$', ev[2])
            if m and res and res[-1][0] == 'ins':
                prev = re.match(r'mov a, 0x([0-9a-f]{2})$', res[-1][2])
                if prev:
                    v = int(prev.group(1), 16)
                    off = -(v & 0x7f) if v & 0x80 else v
                    nbytes = res[-1][1] + ev[1]
                    res[-1] = ['acc', ROUTINE_KIND[m.group(1)], off, nbytes]
                    continue
            m = re.match(r'cal :stackvar(get8|get16|set8|set16)$', ev[2])
            if m:
                nbytes = ev[1]
                # the dsdi load (mov ds, mov di) and the a operand (xor a / mov a, 0x01) in front of the call
                while res and res[-1][0] == 'ins' and re.match(r'(mov ds, 0x|mov di, 0x|xor a$|mov a, 0x01$)',
                                                                res[-1][2]):
                    nbytes += res.pop()[1]
                res.append(['long', LONG_ROUTINE_KIND[m.group(1)], nbytes])
                continue
        res.append(ev)
    return res


def function_files(work, prog):
    own = set()
    for name in PROGRAMS[prog]:
        own.update(FUNC_DEF.findall(read(os.path.join(work, name))))
    return own


def is_call(text):
    return bool(re.match(r'(cal|clr) ', text))


DSDI = re.compile(r'\b(ds|di|dsdi)\b')


def uses_dsdi(text):
    return bool(DSDI.search(text)) and not is_call(text)


def is_flow(text):
    return bool(re.match(r'(jmp|jmr|jrx|ret)', text))


def i2_extras(sizes, functions):
    """I2 overhead from the listing: returns {'eager': {...}, 'lazy': {...}} with counts and bytes."""
    prologue = sizes['i2_prologue']
    reload_ = sizes['i2_reload']
    save_restore = sizes['i2_save'] + sizes['i2_restore']
    eager = collections.Counter()
    lazy = collections.Counter()
    for fname, events in functions:
        if fname is None:
            continue
        if not any(e[0] == 'acc' for e in events):
            continue
        # eager: base always valid except inside a run of dsdi uses, which is closed by a call (reloaded
        # after it) or paid with a save/restore pair
        eager['prologue'] += 1
        run_open = False
        dirty = True
        first = True
        for ev in events:
            kind = ev[0]
            if kind == 'ins':
                text = ev[2]
                if is_call(text):
                    eager['reload'] += 1
                    run_open = False
                    dirty = True
                elif uses_dsdi(text):
                    run_open = True
                    dirty = True
                elif is_flow(text) and run_open:
                    eager['saverestore'] += 1
                    run_open = False
            elif kind == 'long':
                eager['reload'] += 1
                run_open = False
                dirty = True
            elif kind == 'label':
                dirty = True
            elif kind == 'acc':
                if run_open:
                    eager['saverestore'] += 1
                    run_open = False
                if dirty:
                    lazy['first' if first else 'reload'] += 1
                    first = False
                    dirty = False
        if run_open:
            eager['saverestore'] += 1
    cost = {
        'eager': {'prologue': (eager['prologue'], eager['prologue'] * prologue),
                  'reload': (eager['reload'], eager['reload'] * reload_),
                  'saverestore': (eager['saverestore'], eager['saverestore'] * save_restore)},
        'lazy': {'prologue': (lazy['first'], lazy['first'] * prologue),
                 'reload': (lazy['reload'], lazy['reload'] * reload_)},
    }
    return cost


def program_size(path, listed):
    """Bytes of the program: sys_codeend - org from the listing (long .db strings are listed truncated, so
    the sum of the listed bytes is a little smaller)."""
    org = end = None
    for line in read(path).splitlines():
        m = re.match(r'\s*[0-9a-f]{4}\s+\.org 0x([0-9a-f]+)', line)
        if m and org is None:
            org = int(m.group(1), 16)
        m = re.match(r'([0-9a-f]{4})\s.*\bsys_codeend:', line)
        if m:
            end = int(m.group(1), 16)
    if org is None or end is None:
        return listed
    return end - org


def analyse(work, prog, sizes):
    functions = parse_listing(os.path.join(work, prog + '.lst'))
    own = function_files(work, prog)
    total = 0
    census = collections.Counter()   # (region, kind, off) -> count; off 'long' for the long form
    bytes_ = collections.Counter()   # (region, kind, off) -> today's bytes
    stray = collections.Counter()
    for fname, events in functions:
        region = 'own' if (fname is None or fname in own) else 'lib'
        for ev in events:
            if ev[0] == 'ins':
                total += ev[1]
                if re.match(r'cal :stack(var|off|head)', ev[2]) and not ev[2].startswith('cal :stackheadrll8'):
                    stray[ev[2]] += 1
            elif ev[0] == 'acc':
                total += ev[3]
                census[(region, ev[1], ev[2])] += 1
                bytes_[(region, ev[1], ev[2])] += ev[3]
            elif ev[0] == 'long':
                total += ev[2]
                census[(region, ev[1], 'long')] += 1
                bytes_[(region, ev[1], 'long')] += ev[2]
    total = program_size(os.path.join(work, prog + '.lst'), total)
    extras = i2_extras(sizes, functions)
    return {'total': total, 'census': census, 'bytes': bytes_, 'stray': stray, 'i2': extras}


def project(sizes, res):
    """{model: bytes} and the I2 breakdown for one analysed program."""
    today_access = sum(res['bytes'].values())
    out = {}
    for model in MODELS:
        if model == 'T0':
            out[model] = res['total']
            continue
        delta = 0
        for (region, kind, off), n in res['census'].items():
            if off == 'long':
                continue
            delta += n * (model_size(sizes, model, kind, off) - sizes[('T0', kind, off_class(off))])
        extra = 0
        if model == 'I2 eager':
            extra = sum(b for _, b in res['i2']['eager'].values())
        elif model == 'I2 lazy':
            extra = sum(b for _, b in res['i2']['lazy'].values())
        out[model] = res['total'] + delta + extra
    return out, today_access


def classes(off):
    if off == 'long':
        return 'long'
    return 'short +' if off >= 0 else 'short -'


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def print_census(prog, res):
    census, bytes_ = res['census'], res['bytes']
    print('### %s: variable accesses (flat build, %d B)' % (TITLES[prog], res['total']))
    print()
    cols = [(r, c) for r in ('own', 'lib') for c in ('short +', 'short -', 'long')]
    print('| kind | ' + ' | '.join('%s %s' % (r, c) for r, c in cols) + ' | all | all, today B | of which R1 set (\\|off\\| 0-%d) |'
          % R1_MAX)
    print('| :--- |' + ' ---: |' * (len(cols) + 3))
    totals = collections.Counter()
    for kind in KINDS:
        row = []
        n_all = b_all = r1 = 0
        for r, c in cols:
            n = sum(v for (rr, kk, off), v in census.items() if rr == r and kk == kind and classes(off) == c)
            row.append(n)
            totals[(r, c)] += n
        for (rr, kk, off), v in census.items():
            if kk == kind:
                n_all += v
                b_all += bytes_[(rr, kk, off)]
                if off != 'long' and abs(off) <= R1_MAX:
                    r1 += v
        totals['all'] += n_all
        totals['bytes'] += b_all
        totals['r1'] += r1
        print('| %s | %s | %d | %d | %d |' % (KIND_NAME[kind], ' | '.join(str(x) for x in row), n_all, b_all, r1))
    print('| **all** | %s | %d | %d | %d |' % (' | '.join(str(totals[c]) for c in cols), totals['all'], totals['bytes'],
                                                 totals['r1']))
    own_b = sum(v for (r, k, o), v in bytes_.items() if r == 'own')
    lib_b = sum(v for (r, k, o), v in bytes_.items() if r == 'lib')
    print()
    print('Today\'s bytes spent on variable access: %d B = %.1f%% of the program (own functions %d B, library '
          'functions %d B). Short offsets with |off| <= %d (either sign): %.0f%% of the accesses; negative '
          'offsets: %.0f%%.' % (totals['bytes'], pct(totals['bytes'], res['total']), own_b, lib_b, R1_MAX,
                                pct(totals['r1'], totals['all']),
                                pct(sum(v for (r, k, o), v in census.items() if o != 'long' and o < 0),
                                    totals['all'])))
    if res['stray']:
        print()
        print('Other stack-routine calls not counted as accesses: %s.'
              % ', '.join('%s x%d' % kv for kv in sorted(res['stray'].items())))
    print()


def print_projection(sizes, results):
    print('### Projected program size per code model (whole program, own and library generated code)')
    print()
    print('| program | model | bytes | delta B | delta % |')
    print('| :--- | :--- | ---: | ---: | ---: |')
    for prog, res in results.items():
        proj, _ = project(sizes, res)
        for model in MODELS:
            d = proj[model] - proj['T0']
            print('| %s | %s | %d | %+d | %+.1f%% |' % (TITLES[prog], model, proj[model], d, pct(d, proj['T0'])))
    print()
    print('### I2 overhead counted from the listing (bytes beyond the access sequences)')
    print()
    print('| program | variant | prologues | base reloads | dsdi save/restore | overhead B |')
    print('| :--- | :--- | ---: | ---: | ---: | ---: |')
    for prog, res in results.items():
        for variant in ('eager', 'lazy'):
            c = res['i2'][variant]
            sr = c.get('saverestore', (0, 0))
            print('| %s | %s | %d (%d B) | %d (%d B) | %d (%d B) | %d |'
                  % (TITLES[prog], variant, c['prologue'][0], c['prologue'][1], c['reload'][0], c['reload'][1],
                     sr[0], sr[1], sum(b for _, b in c.values())))
    print()


def print_prototypes(sizes):
    print('### Prototype access sequences (assembled by bc81asmc; sizes from the map)')
    print()
    print('Offset classes: `+n` = a positive offset >= 2 (here 5), `-n` = a negative offset <= -2 (here -5); `+1`, '
          '`-1` and `0` are the cheaper `inc`/`dec`/no-add cases. T0 and R1 sizes do not depend on the offset.')
    print()
    print('| model | kind | offset | bytes | sequence |')
    print('| :--- | :--- | :--- | ---: | :--- |')
    for model in ('T0', 'R1', 'I1', 'I2'):
        for kind in KINDS:
            reps = (5, -5) if model in ('T0', 'R1') else (5, -5, 1, -1, 0)
            for off in reps:
                label = '0' if off == 0 else ('+n' if off == 5 else ('-n' if off == -5 else '%+d' % off))
                print('| %s | %s | %s | %d | `%s` |' % (model, KIND_NAME[kind], label, sizes[(model, kind, off)],
                                                     '; '.join(sequence(model, kind, off))))
    print()
    print('| I2 helper | bytes | sequence |')
    print('| :--- | ---: | :--- |')
    for name, seq, note in (('i2_prologue', I2_PROLOGUE, 'function prologue (csci free at entry)'),
                            ('i2_reload', I2_RELOAD, 'reload after a call (keeps csci, the result)'),
                            ('i2_save', I2_SAVE, 'save dsdi around a use as operand'),
                            ('i2_restore', I2_RESTORE, 'restore it')):
        print('| %s | %d | `%s` |' % (note, sizes[name], '; '.join(seq)))
    print()
    print('R1 sizes assume entries `sv_<gt8|gt16|st8|st16>_<0..7>` (and `_m<1..7>` for negative offsets; R1p: positive '
          'only), each a 3 B `cal` of a runtime entry that has the offset built in. R1 covers |off| 0-%d.' % R1_MAX)
    print()


def print_sanity(results):
    rows = {}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'src', 'bc', 'code_size.csv')
    with open(path, encoding='utf8', newline='') as f:
        for row in csv.DictReader(f):
            rows[row['program']] = row
    print('### Sanity: today\'s totals against src/bc/code_size.csv (latest rows)')
    print()
    print('| program | this build (flat) | csv flat row | diff | csv date | csv linked prg row |')
    print('| :--- | ---: | ---: | ---: | :--- | ---: |')
    notes = []
    for prog, res in results.items():
        row = rows.get(CSV_ID[prog])
        prg = rows.get(PRG_ID[prog])
        if row and row['bytes']:
            diff = res['total'] - int(row['bytes'])
            print('| %s | %d | %s | %+d | %s | %s |' % (TITLES[prog], res['total'], row['bytes'], diff, row['date'],
                                                        prg['bytes'] if prg and prg['bytes'] else '-'))
            if diff:
                notes.append('%s differs by %+d B from its csv row (%s, %s)' % (TITLES[prog], diff, CSV_ID[prog],
                                                                                 row['date']))
        else:
            print('| %s | %d | - | - | - | - |' % (TITLES[prog], res['total']))
            notes.append('%s has no csv row' % TITLES[prog])
    print()
    if notes:
        print('Differences: ' + '; '.join(notes) + '. Flat totals differ from the csv when the tree changed after '
              'the row was recorded (the csv is appended by --record, not by every commit) or when the staged copy '
              'differs from the sources code_size.py reads.')
    else:
        print('All flat totals match the latest csv rows.')
    print()


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: codemodel.py SRC_FOLDER')
    src = sys.argv[1]
    with tempfile.TemporaryDirectory() as work:
        asmc = build(src, work)
        sizes = assemble_prototypes(asmc, work)
        results = {prog: analyse(work, prog, sizes) for prog in PROGRAMS}
    print('# Code model (#17): size only, flat builds on today\'s frame layout')
    print()
    print_prototypes(sizes)
    for prog, res in results.items():
        print_census(prog, res)
    print_projection(sizes, results)
    print_sanity(results)


if __name__ == '__main__':
    main()
