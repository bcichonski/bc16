## #318 guest instructions

`python3 scripts/measurements/baseline.py` on bc64+ (2026-12-29). The master column is a scratch copy of
`origin/master` at `df5847e`, built outside the worktree; it separates this story from #249, #302 and the kernel
changes made after the #301 record. Deltas are final against master.

| Workload | #301 record | master before #318 | #318 final | Δ instructions | Δ % |
|---|---:|---:|---:|---:|---:|
| Boot to `A>` | 24,349 | 22,519 | 22,099 | -420 | -1.87 % |
| `texted.b` compile, BCC | 92,627,816 | 43,421,310 | 43,217,958 | -203,352 | -0.47 % |
| `texted.b` compile, BCC2 | 19,808,311 | 19,149,277 | 18,802,588 | -346,689 | -1.81 % |
| `texted.b` compile, BCC3 | 23,035,275 | 21,533,178 | 20,804,113 | -729,065 | -3.39 % |
| `texted.b` compile, total | 135,471,402 | 84,103,765 | 82,824,659 | -1,279,106 | -1.52 % |
| `BDOS.SYS` link with BLINK | 12,102,977 | 8,193,783 | 8,034,212 | -159,571 | -1.95 % |

## Linked images

Bytes before sector padding. Deltas are final against master.

| Image | #301 record | master before #318 | #318 final | Δ bytes | Δ % |
|---|---:|---:|---:|---:|---:|
| `BDOS.SYS` | 13,788 | 13,838 | 13,136 | -702 | -5.07 % |
| `BCC.PRG` | 19,799 | 19,979 | 19,254 | -725 | -3.63 % |
| `BCC2.PRG` | 18,868 | 18,827 | 17,871 | -956 | -5.08 % |
| `BCC3.PRG` | 18,657 | 18,616 | 18,078 | -538 | -2.89 % |
| `BLINK.PRG` | 18,492 | 18,451 | 17,676 | -775 | -4.20 % |
| `BASM.PRG` | 26,015 | 26,274 | 26,186 | -88 | -0.33 % |
| `BASM2.PRG` | 22,583 | 22,578 | 22,257 | -321 | -1.42 % |
| `TEXTED.PRG` | 9,558 | 9,535 | 9,232 | -303 | -3.18 % |
| `CAT.PRG` | 4,574 | 4,551 | 4,397 | -154 | -3.38 % |
| `CHA.PRG` | 4,068 | 4,045 | 3,912 | -133 | -3.29 % |
| `CP.PRG` | 4,301 | 4,278 | 4,116 | -162 | -3.79 % |
| `FORMAT.PRG` | 7,418 | 7,418 | 7,106 | -312 | -4.21 % |
| `LS.PRG` | 3,940 | 3,917 | 3,766 | -151 | -3.85 % |
| `RM.PRG` | 3,704 | 3,681 | 3,558 | -123 | -3.34 % |
| `CALC.PRG` | 2,963 | 2,963 | 2,878 | -85 | -2.87 % |
| `HELLOWRD.PRG` | 469 | 469 | 459 | -10 | -2.13 % |
| `THEODORE.PRG` | 1,850 | 1,850 | 1,810 | -40 | -2.16 % |

The `scripts/code_size.py` total of all programs goes from 308,241 (master) to 299,161 bytes (-9,080, -2.95 %).
That is net of the new BASM forms, which the total counts twice (`bcc64/` and `prg/` rows): 2 x (743 + 508) bytes as
measured below. Without them the template saves about 11,582 bytes (-3.76 %), in line with the planned -3.8 %.
`--record` appended 39 rows to `src/bc/code_size.csv`, and `--check` passed afterwards.

## BASM.PRG and BASM2.PRG

"Forms only" is the new frame forms built with the unchanged `bc` (no `E5` constant stores).

| Image | Before | Forms only | Final | Limit (bytes) | Room (bytes) |
|---|---:|---:|---:|---:|---:|
| `BASM.PRG` | 26,274 | 27,017 (+2.83 %) | 26,186 (-0.33 %) | 32,640 | 6,454 |
| `BASM2.PRG` | 22,578 | 23,086 (+2.25 %) | 22,257 (-1.42 %) | 32,640 | 10,383 |

## Other room

| Image | Budget (bytes) | Room (bytes) |
|---|---:|---:|
| `BCC3.PRG` | 30,640 | 12,562 |
| `TEXTED.PRG` | 14,336 | 5,104 |

`BCC3.PRG` has 10,594 bytes to its `#heap` at `0xd000`, and `TEXTED.PRG` has 7,152 bytes to its `#heap` at `0xa000`.
