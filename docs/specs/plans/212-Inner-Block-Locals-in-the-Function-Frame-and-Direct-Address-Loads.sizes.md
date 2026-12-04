# #212 code size: inner-block locals in the function frame, direct address loads

Old = latest CSV row before `--record`; new = the row appended by `python3 scripts/code_size.py --record` after a clean full rebuild (2026-12-04).

| Program | CSV row used | Old (bytes) | New (bytes) | Change (bytes) | Change (%) |
| :--- | :--- | ---: | ---: | ---: | ---: |
| BDOS.SYS | `prg/bdos` | 16799 | 16415 | -384 | -2.3 % |
| BLINK | `bcc64/blink` (no `prg/blink` row exists) | 23552 | 22828 | -724 | -3.1 % |
| BASM | `prg/basm` | 28626 | 27922 | -704 | -2.5 % |
| BASM2 | `prg/basm2` | 25340 | 24672 | -668 | -2.6 % |
| texted | `prg/texted` | 11619 | 11395 | -224 | -1.9 % |

Total over all 37 programs in the CSV: 296348 -> 289256 bytes (-7092, -2.4 %).

`generated.py src` copy counts, before (master) -> after, for the `cs:ci -> ds:di` column (constant or address loaded straight into ds:di, no longer copied through cs:ci):

| Program | Before | After |
| :--- | ---: | ---: |
| blink | 97 | 56 |
| basm | 25 | 25 |
| basm2 | 57 | 28 |
| texted | 44 | 44 |

The column counts only copies before `cal :peek16`. The copies left after the change are all variable or expression addresses (out of scope): no constant or label copy remains. The non-commutative constant right operands (`psh`/`mov cs`/`mov ci`/copy/`pop`, before: BLINK 70, BASM 88, BASM2 69, texted 28) are not in this column; none remain either.

The `scope+=` column is unchanged at 4 / 11 / 2 / 1 (blink / basm / basm2 / texted).

No runtime or library entry was added, so BLINK table fill can only drop, not grow.

Inner blocks emitted no STACKHEAD moves before this change (T1 changes no program's size), so the saving here is T2's.
