#!/usr/bin/env python3
"""Object file size against code size, before and after #188 (two-pass `--obj`).

Usage: python3 scripts/measurements/objsize.py src OLD_SRC [file.basm ...]

`src` is the current tree, `OLD_SRC` a directory with `bof.py` and `bc81asmc/` of the old assembler (for
example the tree of origin/master copied elsewhere). Each source is copied to a scratch directory and
assembled with both assemblers (`bc81asmc.py --obj`). Prints, per file, the code bytes (the CODE records),
the .o size before and after, the .o/code ratios and the record counts (LABEL, fixes) after.
Without file arguments it measures bcos, boot, helloworld and a few larger compiled B objects (they need the
`*.obj.basm` files that `buildos`/`buildapps` leave in src/bdos).
See docs/07-toolchain-design.md, "Object file format".
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT = ['bc81asmc/bcOS/bcos.basm', 'bdos/boot.basm', 'bdos/helloworld.obj.basm', 'bdos/bdos.obj.basm',
           'bdos/strings.obj.basm', 'bdos/bdio.obj.basm', 'bdos/texted.obj.basm', 'bc/runtime.basm']


def assemble(root, source, work):
    env = dict(os.environ, PYTHONPATH=root)
    subprocess.run([sys.executable, os.path.join(root, 'bc81asmc', 'bc81asmc.py'), '--obj', source],
                   cwd=work, env=env, check=True, stdout=subprocess.DEVNULL)
    with open(source[:-len('.basm')] + '.o', 'rb') as f:
        return f.read()


def main():
    src, old = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    sys.path.insert(0, src)
    import bof
    files = sys.argv[3:] or DEFAULT
    print('%-26s %7s %9s %8s %7s %7s %6s %6s' % ('file', 'code', '.o before', '.o after', 'before', 'after',
                                                  'LABEL', 'fixes'))
    for rel in files:
        with tempfile.TemporaryDirectory() as work:
            copy = os.path.join(work, os.path.basename(rel).replace('.obj.basm', '.basm'))  # module name as bc --obj
            source = Path(src) / rel
            shutil.copy(source, copy)
            # Includes, even nested ones, resolve beside the main source.
            for header in source.parent.glob('*.h'):
                shutil.copy(header, work)
            before = assemble(old, copy, work)
            after = assemble(src, copy, work)
        recs = bof.read_records(after)
        code = sum(len(r.fields['bytes']) for r in recs if r.tag == bof.TAG_CODE)
        code_before = sum(len(r.fields['bytes']) for r in bof.read_records(before) if r.tag == bof.TAG_CODE)
        assert code == code_before, rel
        labels = sum(1 for r in recs if r.tag == bof.TAG_LABEL)
        fixes = sum(len(r.fields['offsets']) if 'offsets' in r.fields else len(r.fields['entries'])
                    for r in recs if r.tag in (bof.TAG_ABS16, bof.TAG_REL15, bof.TAG_HI8, bof.TAG_LO8,
                                               bof.TAG_REL7, bof.TAG_HILO))
        print('%-26s %7d %9d %8d %7.2f %7.2f %6d %6d' % (os.path.basename(rel), code, len(before), len(after),
                                                        len(before) / code, len(after) / code, labels, fixes))


if __name__ == '__main__':
    main()
