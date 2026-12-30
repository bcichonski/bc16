# #356 measurements: sizes and guest instructions

Measured 2026-12-30 on bc64+ (the default profile). **Before** is a clean build of `origin/master` (`0982d03`) made from
`git archive` in a scratch folder (`$REF`); **after** is the build of this branch in the repository (the nine changed
sources of T1-T3 plus their tests). Both builds ran `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`
(which also builds `os128.bdd`).

```bash
mkdir $REF && git archive origin/master | tar -x -C $REF
(cd $REF/src && ./buildos && ./buildtools && ./buildapps && ./makedisc)
(cd src      && ./buildos && ./buildtools && ./buildapps && ./makedisc)
```

## Sizes

Linked bytes before sector padding. `BDOS.SYS` and the disc programs are the `prg/` rows of `scripts/code_size.py`
(equal to `stat -c %s src/bdos/*.prg`); BCC, BCC2, BCC3, BLINK, BASM and BASM2 are `stat -c %s <tree>/src/build/asm/*.prg`;
the 128 `BDOS.SYS` is `stat -c %s <tree>/src/build/bdos128/bdos128.prg`.

| Image | Before | After | Δ bytes | Δ % |
| :--- | ---: | ---: | ---: | ---: |
| `BDOS.SYS` | 13,359 | 13,204 | -155 | -1.16 % |
| 128 `BDOS.SYS` (`bdos128.prg`; kernel 13,171 to 13,016) | 14,579 | 14,424 | -155 | -1.06 % |
| `BCC.PRG` | 20,290 | 20,181 | -109 | -0.54 % |
| `BCC2.PRG` | 18,904 | 18,795 | -109 | -0.58 % |
| `BCC3.PRG` | 19,022 | 18,915 | -107 | -0.56 % |
| `BLINK.PRG` | 17,676 | 17,577 | -99 | -0.56 % |
| `BASM.PRG` | 26,186 | 26,071 | -115 | -0.44 % |
| `BASM2.PRG` | 22,257 | 22,144 | -113 | -0.51 % |
| `TEXTED.PRG` | 9,232 | 9,071 | -161 | -1.74 % |
| `CAT.PRG` | 4,397 | 4,260 | -137 | -3.12 % |
| `CHA.PRG` | 3,912 | 3,781 | -131 | -3.35 % |
| `CP.PRG` | 4,116 | 3,985 | -131 | -3.18 % |
| `FORMAT.PRG` | 7,106 | 6,975 | -131 | -1.84 % |
| `LS.PRG` | 3,766 | 3,645 | -121 | -3.21 % |
| `RM.PRG` | 3,558 | 3,427 | -131 | -3.68 % |
| `CALC.PRG` | 2,878 | 2,829 | -49 | -1.70 % |
| `HELLOWRD.PRG` | 459 | 432 | -27 | -5.88 % |
| `THEODORE.PRG` | 1,810 | 1,747 | -63 | -3.48 % |

The sum reported by `python3 scripts/code_size.py` (flat and linked rows together) fell from 302,620 to 299,097 bytes
(-3,523, -1.16 %). The "before" report is `python3 scripts/code_size.py --root $REF --csv /dev/null` (every row `new`; its
numbers equal the last rows of `src/bc/code_size.csv` before this change); the "after" report is
`python3 scripts/code_size.py`. `python3 scripts/code_size.py --record` then appended 34 rows dated 2026-12-30 (`module/pre`
has the same size and a new hash, as its source changed).

Kernel maps (`grep __end src/bdos/bdos.map`, `src/build/bdos128/bdos.map`; same files in `$REF`):

| | Before | After |
| :--- | :--- | :--- |
| legacy `__end` | `0x432f` | `0x4294` |
| legacy room to `0x5c00` | 6,353 bytes | 6,508 bytes |
| legacy sectors on disc (D22), boot sector byte `0x3d` of `os.bdd` | 105, `0x88` | 104, `0x87` |
| 128 `__end` | `0x35f3` | `0x3558` |
| 128 room to the code limit `0x3ad0` | 1,245 bytes | 1,400 bytes |
| 128 room to the used-sector map `0x3ed0` | 2,269 bytes | 2,424 bytes |
| 128 sectors, byte `0x3d` of `os128.bdd` | 114, `0x91` | 113, `0x90` |

The byte `0x3d` values were read from the built `os.bdd` and `os128.bdd` of both trees. `python3 scripts/check_memory_map.py`
exits 0 on this build (13 maps checked; 128 layout OK, 11 maps checked).

## Guest instructions (net, D-7)

Each figure is the session minus a boot-and-`exit` session on the same discs (the #107 D6 difference method). The B disc
of the print sessions is the same file for both sides: `utils.bdd` of the reference tree plus the text file `LS.B`
(`src/bdos/ls.b` of the reference tree, put on it with `disc_put` and `ftool_text.encode_text`). A is the `os.bdd` of
each tree. The script is below; run `python3 -I printmeas.py TREE $REF` (it imports `Measure` from
`scripts/measurements/baseline.py`, with `TREE`'s `src` first on `sys.path`). The compile row is
`python3 scripts/measurements/baseline.py --root $REF --workload compile` (before) and
`python3 scripts/measurements/baseline.py --workload compile` (after), run from the repository root.

| Run (net guest instructions) | Before | After | Δ | Δ % |
| :--- | ---: | ---: | ---: | ---: |
| `ls -a b:` | 136,226 | 78,946 | -57,280 | -42.05 % |
| `ls b:` | 122,144 | 73,104 | -49,040 | -40.15 % |
| `cat -c b:ls.b` | 1,572,502 | 1,168,833 | -403,669 | -25.67 % |
| `texted.b` compile, BCC | 43,417,717 | 32,078,694 | -11,339,023 | -26.12 % |
| `texted.b` compile, BCC2 | 18,952,040 | 11,048,392 | -7,903,648 | -41.70 % |
| `texted.b` compile, BCC3 | 20,833,969 | 12,063,921 | -8,770,048 | -42.09 % |
| `texted.b` compile, total | 83,203,726 | 55,191,007 | -28,012,719 | -33.67 % |

The outputs of the print sessions have the same length on both sides (452, 350 and 6,938 bytes) and hold no `error`.
The boot-and-`exit` sessions use each tree's own `os.bdd` (25,403 before, 14,936 after instructions, executed), so the
difference is part of the saving, not the common base. Not compared, because their inputs change with this story: the
`BDOS.SYS` link with BLINK and BASM on `bdioa.basm`.

## Deliberate deviation: `printf` (D-10)

The old `printf` helper read the extra-argument offset as sign-magnitude, so the 63rd extra argument (offset `0x80`) gave
offset 0 (the state word) and offset `0x82` gave -2: garbage was printed. The new frame-instruction form reads the argument
at `4 + 2*i`, as `docs/05-bdos.md` and G16 define it, up to offset `0xfe`. This is **not** "behaves as before" for a call
with 63 or more extra arguments; the longest `printf` call in the repository passes 6, and a unit test pins offsets `0x7e`
and `0x80`. Name it in the PR text.

## Script of the print sessions

```python
"""Print-heavy sessions of #356 T4: python3 printmeas.py TREE REFTREE"""
import importlib.util, os, shutil, sys, tempfile
tree, ref = (os.path.abspath(a) for a in sys.argv[1:3])
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(tree, 'src'))
spec = importlib.util.spec_from_file_location('baseline', '/c/workspace/bc16-356/scripts/measurements/baseline.py')
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
b.SRC = os.path.join(tree, 'src')
with tempfile.TemporaryDirectory() as work:
    m = b.Measure('bc64+', work)
    b.check_tree(b.SRC)
    # B disc made from the reference tree: its utils.bdd plus one text file
    bdisc = os.path.join(work, 'refB.bdd')
    shutil.copyfile(os.path.join(ref, 'src', 'utils.bdd'), bdisc)
    text = open(os.path.join(ref, 'src', 'bdos', 'ls.b'), 'rb').read().replace(b'\r\n', b'\n')
    m.h.disc_put(bdisc, 'LS.B', m.ftool_text.encode_text(text)[0], attributes=m.lib.ATTR_RW)
    def go(keys):
        r = m.run(m.os_disk, bdisc, keys, 200000000)
        assert r.end == b.END_HALT, r.end
        return r
    boot = go(b'exit\n')
    print('boot-and-exit', boot.instructions)
    for label, keys in (('ls -a b:', b'ls -a b:\nexit\n'), ('ls b:', b'ls b:\nexit\n'), ('cat -c b:ls.b', b'cat -c b:ls.b\nexit\n')):
        r = go(keys)
        print(label, r.instructions - boot.instructions, 'executed', r.instructions, 'outlen', len(r.output), 'error' in r.output.decode('latin1'))
        if label != 'ls b:': print(r.output[-300:].decode('latin1').replace('\r', '')[:300])
```
