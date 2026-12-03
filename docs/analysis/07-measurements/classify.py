import re, sys, collections, glob, os
d = sys.argv[1]
own_files = {'blink': ['blink.b'], 'basm': ['basm.b','rdr.b','pre.b','basmi.b'], 'basm2': ['basm2.b','bofw.b','basmi.b'], 'texted': ['texted.b']}
line_re = re.compile(r'^([0-9a-f]{4})  ((?:[0-9a-f]{2} )+)\s*(.*)$')
for prog, files in own_files.items():
    own = set()
    for f in files:
        for m in re.finditer(r'^(?:byte|word|void)\s+(\w+)\s*\(', open(os.path.join(d, f), encoding='latin-1').read(), re.M):
            own.add(m.group(1))
    lines = open(os.path.join(d, prog + '.lst'), encoding='latin-1').read().splitlines()
    fn = None; items = []
    for l in lines:
        m = re.match(r'\s*;FUNCTION (\w+)', l)
        if m: fn = m.group(1); continue
        if re.match(r'\s*;END OF FUNCTION', l): fn = None; continue
        m = line_re.match(l)
        if m and fn in own:
            n = len(m.group(2).split()); ins = m.group(3).split(';')[0].strip()
            items.append((n, ins))
    cat = collections.Counter(); cnt = collections.Counter()
    i = 0
    while i < len(items):
        n, ins = items[i]
        nxt = items[i+1][1] if i+1 < len(items) else ''
        def take(c, k):
            global i
            b = sum(x[0] for x in items[i:i+k]); cat[c] += b; cnt[c] += 1; i += k
        if ins.startswith('mov a, 0x') and nxt.startswith('cal :stackheadrll8'): take('frame +=/-= (STACKHEAD)', 2); continue
        if ins.startswith('mov a, 0x') and re.match(r'cal :stackvar8gt', nxt): take('variable read', 2); continue
        if ins.startswith('mov a, 0x') and re.match(r'cal :stackvar8st', nxt): take('variable write / argument store', 2); continue
        seq = [x[1] for x in items[i:i+4]]
        if seq == ['mov cs, 0x00', 'mov ci, a', 'mov a, cs', 'or ci']: take('flag -> word -> test (after compare)', 4); continue
        if seq[:2] == ['mov a, cs', 'or ci']: take('word zero test (mov a,cs; or ci)', 2); continue
        if re.match(r'cal :(eq16|gt16|gteq16|lt16|neq16|eq8|gt8)', ins): take('compare helper call', 1); continue
        if re.match(r'cal :(peek|poke)', ins): take('peek/poke helper call', 1); continue
        if ins.startswith('cal :F') or ins.startswith('cal :F_'): take('call to a B function', 1); continue
        if ins.startswith('cal'): take('other runtime call', 1); continue
        if ins.startswith(('jrx','jmr','jmp')): take('jumps', 1); continue
        if ins.startswith(('psh','pop')): take('psh/pop (expression temps)', 1); continue
        if ins.startswith('.db') or ins.startswith('.mv') and False: take('string data', 1); continue
        if re.match(r'mov (cs|ci|ds|di|a), 0x', ins) or ins.startswith('.mv'): take('constants / addresses', 1); continue
        if re.match(r'mov \w+, \w+$', ins): take('register moves', 1); continue
        if ins == 'ret': take('ret', 1); continue
        if ins == 'nop': take('nop', 1); continue
        take('ALU and other', 1)
    total = sum(cat.values())
    print('== %s own code (flat) %d B' % (prog, total))
    for c, b in cat.most_common():
        print('  %-40s %6d B %5.1f%%  (%d)' % (c, b, 100*b/total, cnt[c]))
