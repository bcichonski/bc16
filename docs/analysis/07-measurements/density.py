#!/usr/bin/env python3
"""Code density of the B tools: bytes of linked code per source line, code line and statement.

Usage: python3 docs/analysis/07-measurements/density.py src

Needs a fully built tree (cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc).
For each program it links with blink.link_program and prints one row per module: the kept and
total section bytes, the number of kept sections, the source line counts (all lines, code lines,
statements), the bytes per line / code line / statement, and the .o file size over the total
section size. Modules with no .b source (assembly) print only the sizes.
Statements are ';' plus the words if / while / else, outside strings and comments.
See docs/analysis/07-self-hosted-compiler.md, "Appendix: measurements".
"""
import os
import re
import sys

PROGRAMS = [('bdos/bdos', 'bdos'), ('bdos/texted', 'bdos'), ('bdos/ls', 'bdos'), ('bdos/cp', 'bdos'),
            ('bdos/format', 'bdos'), ('bdos/cat', 'bdos'), ('build/asm/basm', 'build/asm'),
            ('build/asm/basm2', 'build/asm'), ('build/asm/blink', 'build/asm')]
STRING = re.compile(r'"([^"\\]|\\.)*"')
KEYWORD = re.compile(r'\b(if|while|else)\b')


def count(path):
    """(all lines, code lines, statements) of a B source file."""
    with open(path, encoding='latin-1') as f:
        lines = f.read().splitlines()
    code = stmts = 0
    for line in lines:
        text = STRING.sub('""', line.strip()).split('//')[0].strip()
        if text:
            code += 1
        stmts += text.count(';') + len(KEYWORD.findall(text))
    return len(lines), code, stmts


def find_source(src, folder, stem):
    for cand in (os.path.join(src, folder, stem + '.b'), os.path.join(src, 'bcc64', stem + '.b'),
                 os.path.join(src, 'bdos', stem + '.b')):
        if os.path.exists(cand):
            return cand
    return None


def main():
    if len(sys.argv) != 2:
        sys.exit('usage: density.py SRC_FOLDER')
    src = sys.argv[1]
    sys.path.insert(0, src)
    import blink
    print('%-8s %-10s %-4s %7s %7s %5s %6s %6s %6s %7s %7s %7s %6s'
          % ('program', 'module', 'kind', 'kept', 'total', 'secs', 'lines', 'code', 'stmts',
             'B/line', 'B/code', 'B/stmt', '.o/tot'))
    for prog, folder in PROGRAMS:
        link = blink.link_program(os.path.join(src, prog))
        if not link.ok:
            sys.exit('cannot link %s (is the tree built?): %s' % (prog, '; '.join(link.errors)))
        pname = os.path.basename(prog)
        kept_all = main_kept = 0
        for m in link.modules:
            kept = sum(s.size for s in m.sections if s.kept)
            total = sum(s.size for s in m.sections)
            nsec = sum(1 for s in m.sections if s.kept)
            kept_all += kept
            if m.name.lower() == pname:
                main_kept = kept
            osize = os.path.getsize(m.path) if m.path and os.path.exists(m.path) else 0
            ratio = '%.2f' % (osize / total) if osize and total else '-'
            source = find_source(src, folder, m.name.lower())
            head = '%-8s %-10s %-4s %7d %7d %5d' % (pname, m.name, 'B' if source else 'asm',
                                                    kept, total, nsec)
            if source:
                lines, code, stmts = count(source)
                print('%s %6d %6d %6d %7.1f %7.1f %7.1f %6s'
                      % (head, lines, code, stmts, total / lines, total / code,
                         total / max(stmts, 1), ratio))
            else:
                print('%s %6s %6s %6s %7s %7s %7s %6s' % (head, '-', '-', '-', '-', '-', '-', ratio))
        print('%-8s %-10s %-4s %7d  image %d B, own code %d B, other modules %d B'
              % (pname, 'ALL', '', kept_all, len(link.image), main_kept, kept_all - main_kept))


if __name__ == '__main__':
    main()
