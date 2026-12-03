#!/usr/bin/env python3
"""Where the generated code goes: bytes per construct in the own functions of BLINK, BASM, BASM2 and texted.

Usage: python3 docs/analysis/07-measurements/generated.py src

Needs a fully built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc), because
it takes the staged sources from src/build/asm/ and the assembly modules from src/bdos/. In a temporary
folder (nothing is written into src) it compiles each program flat (python3 bc/bc.py NAME.b) and
assembles it with a listing (python3 bc81asmc/bc81asmc.py NAME.basm --lst NAME.lst). Then it
classifies every listed byte inside the program's own functions (functions defined in its own .b
files; library functions are left out) by instruction pattern, and prints:
  1. per program a table of bytes, share and count per construct;
  2. per program the STACKHEAD += adjustments that wrap a call against those that open a { } scope,
     the cs:ci -> ds:di copies before peek, the byte stores of a word constant, and the distribution
     of the variable offsets in variable reads (absolute value below 8 or not, and negative).
See docs/analysis/07-self-hosted-compiler.md, "Where the generated code goes" and "Appendix: measurements".
"""
import collections
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

PROGRAMS = {'blink': ['blink.b'], 'basm': ['basm.b', 'rdr.b', 'pre.b', 'basmi.b'],
            'basm2': ['basm2.b', 'bofw.b', 'basmi.b'], 'texted': ['texted.b']}
LINE = re.compile(r'^([0-9a-f]{4})  ((?:[0-9a-f]{2} )+)\s*(.*)$')
FUNC_DEF = re.compile(r'^(?:byte|word|void)\s+(\w+)\s*\(', re.M)


def build(src, work):
    """Copy the staged sources into work and compile + assemble the four programs flat."""
    asm = os.path.join(src, 'build', 'asm')
    for pattern in ('*.b', '*.h', '*a.basm'):
        for f in glob.glob(os.path.join(asm, pattern)):
            shutil.copy(f, work)
    for f in glob.glob(os.path.join(src, 'bdos', '*a.basm')):
        shutil.copy(f, work)
    bc = os.path.abspath(os.path.join(src, 'bc', 'bc.py'))
    asmc = os.path.abspath(os.path.join(src, 'bc81asmc', 'bc81asmc.py'))
    for prog in PROGRAMS:
        for cmd in ([sys.executable, bc, prog + '.b'],
                    [sys.executable, asmc, prog + '.basm', '--lst', prog + '.lst']):
            r = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
            if r.returncode != 0:
                sys.exit('%s failed (is the tree built?):\n%s%s' % (' '.join(cmd[1:]), r.stdout, r.stderr))


def read(path):
    with open(path, encoding='latin-1') as f:
        return f.read()


def own_items(work, prog):
    """[(bytes, instruction text)] of the own functions of prog, and the listing lines of all of it."""
    own = set()
    for name in PROGRAMS[prog]:
        own.update(FUNC_DEF.findall(read(os.path.join(work, name))))
    lines = read(os.path.join(work, prog + '.lst')).splitlines()
    fn = None
    items = []
    for line in lines:
        m = re.match(r'\s*;FUNCTION (\w+)', line)
        if m:
            fn = m.group(1)
            continue
        if re.match(r'\s*;END OF FUNCTION', line):
            fn = None
            continue
        m = LINE.match(line)
        if m and fn in own:
            items.append((len(m.group(2).split()), m.group(3).split(';')[0].strip()))
    return items, lines


def classify(items):
    cat = collections.Counter()
    cnt = collections.Counter()
    i = 0
    while i < len(items):
        n, ins = items[i]
        nxt = items[i + 1][1] if i + 1 < len(items) else ''
        seq = [x[1] for x in items[i:i + 4]]
        if ins.startswith('mov a, 0x') and nxt.startswith('cal :stackheadrll8'):
            c, k = 'frame += / -= (STACKHEAD)', 2
        elif ins.startswith('mov a, 0x') and nxt.startswith('cal :stackvar8gt'):
            c, k = 'variable read', 2
        elif ins.startswith('mov a, 0x') and nxt.startswith('cal :stackvar8st'):
            c, k = 'variable write / argument store', 2
        elif seq == ['mov cs, 0x00', 'mov ci, a', 'mov a, cs', 'or ci']:
            c, k = 'flag -> word -> test (after compare)', 4
        elif seq[:2] == ['mov a, cs', 'or ci']:
            c, k = 'word zero test (mov a, cs; or ci)', 2
        elif re.match(r'cal :(eq16|gt16|gteq16|lt16|neq16|eq8|gt8)', ins):
            c, k = 'compare helper call', 1
        elif re.match(r'cal :(peek|poke)', ins):
            c, k = 'peek/poke helper call', 1
        elif ins.startswith('cal :F'):
            c, k = 'call to a B function', 1
        elif ins.startswith('cal'):
            c, k = 'other runtime call', 1
        elif ins.startswith(('jrx', 'jmr', 'jmp')):
            c, k = 'jumps', 1
        elif ins.startswith(('psh', 'pop')):
            c, k = 'psh/pop (expression temps)', 1
        elif ins.startswith('.db'):
            c, k = 'string data', 1
        elif re.match(r'mov (cs|ci|ds|di|a), 0x', ins) or ins.startswith('.mv'):
            c, k = 'constants / addresses', 1
        elif re.match(r'mov \w+, \w+$', ins):
            c, k = 'register moves', 1
        elif ins == 'ret':
            c, k = 'ret', 1
        elif ins == 'nop':
            c, k = 'nop', 1
        else:
            c, k = 'ALU and other', 1
        cat[c] += sum(x[0] for x in items[i:i + k])
        cnt[c] += 1
        i += k
    return cat, cnt


def frames(lines):
    """STACKHEAD += adjustments split into call wrappers and scope openers, and a few patterns."""
    ins = []
    for line in lines:
        m = re.match(r'\s*;depth (\d+): STACKHEAD (\+=|-=) (\d+)', line)
        if m:
            ins.append(('depth', m.group(2)))
            continue
        m = LINE.match(line)
        if m:
            ins.append(('ins', m.group(3).split(';')[0].strip()))
        elif re.match(r'\s*;FUNCTION', line):
            ins.append(('fn', ''))
    wrap = scope = 0
    for k, (t, a) in enumerate(ins):
        if t == 'depth' and a == '+=':
            j = k + 1
            call = False
            while j < len(ins) and ins[j][0] == 'ins':
                call = call or ins[j][1].startswith('cal :F')
                j += 1
            if call:
                wrap += 1
            else:
                scope += 1
    word_store = peek_copy = 0
    for k in range(len(ins) - 3):
        s = [x[1] for x in ins[k:k + 4]]
        if (s[0] == 'mov cs, 0x00' and s[1].startswith('mov ci, 0x') and s[2].startswith('mov a, 0x')
                and s[3] == 'cal :stackvar8st8'):
            word_store += 1
        if s[0] == 'mov ds, cs' and s[1] == 'mov di, ci' and s[2].startswith('cal :peek'):
            peek_copy += 1
    return wrap, scope, word_store, peek_copy


def offsets(items):
    """Offsets of variable reads: (|offset| 0-7, |offset| 8-127, negative; bit 7 of the byte is the sign)."""
    low = mid = neg = 0
    for k in range(len(items) - 1):
        m = re.match(r'mov a, 0x([0-9a-f]+)$', items[k][1])
        if m and items[k + 1][1].startswith('cal :stackvar8gt'):
            v = int(m.group(1), 16)
            if v >= 0x80:
                neg += 1
            if (v & 0x7f) < 8:
                low += 1
            else:
                mid += 1
    return low, mid, neg


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: generated.py SRC_FOLDER')
    src = sys.argv[1]
    with tempfile.TemporaryDirectory() as work:
        build(src, work)
        results = {}
        for prog in PROGRAMS:
            items, lines = own_items(work, prog)
            results[prog] = (items, lines) + classify(items)
    print('Bytes per construct in the own functions (flat compile)')
    for prog, (items, lines, cat, cnt) in results.items():
        total = sum(cat.values())
        print('== %s own code %d B' % (prog, total))
        for c, b in cat.most_common():
            print('  %-40s %6d B %5.1f%%  (%d)' % (c, b, 100 * b / total, cnt[c]))
    print()
    print('%-8s %6s %6s %12s %12s %9s %6s %6s %6s' % ('program', 'call+=', 'scope+=', 'cs:ci->ds:di',
          'byte<-word', 'var reads', '|o|<8', '|o|>=8', 'neg'))
    for prog, (items, lines, cat, cnt) in results.items():
        wrap, scope, word_store, peek_copy = frames(lines)
        low, mid, neg = offsets(items)
        n = max(low + mid, 1)
        print('%-8s %6d %7d %12d %12d %9d %5.0f%% %5.0f%% %5.0f%%'
              % (prog, wrap, scope, peek_copy, word_store, low + mid,
                 100 * low / n, 100 * mid / n, 100 * neg / n))


if __name__ == '__main__':
    main()
