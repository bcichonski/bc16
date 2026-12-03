import re, sys, collections, os
d = sys.argv[1]
for prog in ['blink','basm','basm2','texted']:
    L = open(os.path.join(d, prog+'.lst'), encoding='latin-1').read().splitlines()
    ins = []  # (kind, text, bytes)
    for l in L:
        m = re.match(r'\s*;depth (\d+): STACKHEAD (\+=|-=) (\d+)', l)
        if m: ins.append(('depth', m.group(2), int(m.group(3)))); continue
        m = re.match(r'^[0-9a-f]{4}  ((?:[0-9a-f]{2} )+)\s*(.*)$', l)
        if m: ins.append(('ins', m.group(2).split(';')[0].strip(), len(m.group(1).split())))
        m2 = re.match(r'\s*;FUNCTION', l)
        if m2: ins.append(('fn','',0))
    c = collections.Counter()
    for k,(t,a,b) in enumerate(ins):
        if t=='depth' and a=='+=':
            # look ahead until the next depth marker
            j=k+1; call=False
            while j < len(ins) and ins[j][0] != 'depth' and ins[j][0] != 'fn':
                if ins[j][0]=='ins' and ins[j][1].startswith('cal :F'): call=True
                j+=1
            c['call wrapper +=' if call else 'scope +=' ] += 1
    # byte store of a word constant
    w = 0; pk = 0
    for k in range(len(ins)-3):
        s = [x[1] for x in ins[k:k+4]]
        if s[0]=='mov cs, 0x00' and s[1].startswith('mov ci, 0x') and s[2].startswith('mov a, 0x') and s[3]=='cal :stackvar8st8': w+=1
        if s[0]=='mov ds, cs' and s[1]=='mov di, ci' and s[2].startswith('cal :peek'): pk+=1
    print(prog, dict(c), 'byte-store-of-word-const', w, 'ds/di copy before peek', pk)
