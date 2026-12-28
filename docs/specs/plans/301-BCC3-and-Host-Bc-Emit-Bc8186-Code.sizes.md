## #301 guest instructions

Guest instructions from `python3 scripts/measurements/baseline.py` on the #301 working tree
(2026-12-28, CPython 3.14.4). The three compile passes and the link exclude a matching boot-and-exit
session. BLINK produced the host's BDOS.SYS bytes and sector count.

| Workload | #299 bc64 | #301 bc64+ | Δ instructions | Δ % |
|---|---:|---:|---:|---:|
| Boot to `A>` | 52,742 | 24,349 | -28,393 | -53.83 % |
| `texted.b` compile, BCC | 247,721,574 | 92,627,816 | -155,093,758 | -62.61 % |
| `texted.b` compile, BCC2 | 43,615,176 | 19,808,311 | -23,806,865 | -54.58 % |
| `texted.b` compile, BCC3 | 77,529,000 | 23,035,275 | -54,493,725 | -70.29 % |
| `texted.b` compile, total | 368,865,750 | 135,471,402 | -233,394,348 | -63.27 % |
| `BDOS.SYS` link with BLINK | 42,028,346 | 12,102,977 | -29,925,369 | -71.20 % |

## Linked images and room

Linked images in bytes, before sector padding. Both columns come from builds of the same programs.
The base is master `6f8767e` with bc8183 code. The #301 column is the bc8186 working tree on 2026-12-28.

| Image | Base | #301 | Δ bytes | Δ % |
|---|---:|---:|---:|---:|
| `BDOS.SYS` | 15,168 | 13,788 | -1,380 | -9.10 % |
| `BCC.PRG` | 21,569 | 19,799 | -1,770 | -8.21 % |
| `BCC2.PRG` | 20,116 | 18,868 | -1,248 | -6.20 % |
| `BCC3.PRG` | 20,390 | 18,657 | -1,733 | -8.50 % |
| `BLINK.PRG` | 20,026 | 18,492 | -1,534 | -7.66 % |
| `BASM.PRG` | 28,297 | 26,015 | -2,282 | -8.06 % |
| `BASM2.PRG` | 24,503 | 22,583 | -1,920 | -7.84 % |
| `TEXTED.PRG` | 10,691 | 9,558 | -1,133 | -10.60 % |
| `CAT.PRG` | 5,055 | 4,574 | -481 | -9.52 % |
| `CHA.PRG` | 4,477 | 4,068 | -409 | -9.14 % |
| `CP.PRG` | 4,722 | 4,301 | -421 | -8.92 % |
| `FORMAT.PRG` | 8,059 | 7,418 | -641 | -7.95 % |
| `LS.PRG` | 4,317 | 3,940 | -377 | -8.73 % |
| `RM.PRG` | 4,067 | 3,704 | -363 | -8.93 % |
| `CALC.PRG` | 3,336 | 2,963 | -373 | -11.18 % |
| `HELLOWRD.PRG` | 566 | 469 | -97 | -17.14 % |
| `THEODORE.PRG` | 2,120 | 1,850 | -270 | -12.74 % |

BASM is 409 bytes above the older #299 CSV entry (25,606), which predates the #300 encoder tables.
It shrank by 2,282 bytes from master and is 437 bytes below the linked figure (26,452) cited at #299.

| Image | Budget (bytes) | Room (bytes) |
|---|---:|---:|
| `BASM.PRG` | 32,640 | 6,625 |
| `BASM2.PRG` | 32,640 | 10,057 |
| `BCC3.PRG` | 30,640 | 11,983 |
| `TEXTED.PRG` | 14,336 | 4,778 |

BASM uses the 255-sector file limit. BCC3 uses the C20 budget and has 10,015 bytes to its
`#heap` at `0xd000`. TEXTED occupies 75 of the historical 112 sectors, leaving 37 whole sectors.
`utils.bddmanifest` pins only its start at 12/0. The gap to its `#heap` at `0xa000` is 6,826 bytes.

## BLINK fill for BDOS.SYS

`python3 scripts/measurements/blinkfill.py` reports a peak of 52.8 % against the 80 % per-table limit.

| Table | Used (bytes) | Capacity (bytes) | Fill |
|---|---|---|---|
| `BL_MODS` | 480 (12 modules) | 1,280 | 37.5 % |
| `BL_SECS` | 1,320 (132 sections) | 2,500 | 52.8 % |
| `BL_SYMS` | 302 (151 symbols) | 1,024 | 29.5 % |
| `BL_LABS` | 102 (34 labels) | 600 | 17.0 % |
| `BL_REFS` | 994 (419 references, 26 relative fixes) | 4,608 | 21.6 % |
| `BL_NAMES` | 2,601 (134 names) | 6,596 | 39.4 % |
| Total | 5,799 | 16,608 | 34.9 % |

<details>
<summary>Flat programs and module measurements (bytes)</summary>

`python3 scripts/code_size.py --record` appended 40 changed rows. The 13 linked rows appear above.
The base build matched its CSV, and `--check` passed after recording.

| CSV id | Base | #301 | Δ bytes |
|---|---:|---:|---:|
| `bcc64/basm` | 28,303 | 26,021 | -2,282 |
| `bcc64/basm2` | 24,509 | 22,589 | -1,920 |
| `bcc64/bcc` | 21,575 | 19,805 | -1,770 |
| `bcc64/bcc2` | 20,122 | 18,874 | -1,248 |
| `bcc64/bcc3` | 20,396 | 18,663 | -1,733 |
| `bcc64/blink` | 20,032 | 18,498 | -1,534 |
| `bdos/bdos` | 15,174 | 13,794 | -1,380 |
| `bdos/calc` | 3,342 | 2,969 | -373 |
| `bdos/cat` | 5,061 | 4,580 | -481 |
| `bdos/cha` | 4,483 | 4,074 | -409 |
| `bdos/cp` | 4,728 | 4,307 | -421 |
| `bdos/debug` | 177 | 149 | -28 |
| `bdos/fddtest` | 406 | 365 | -41 |
| `bdos/format` | 8,065 | 7,424 | -641 |
| `bdos/helloworld` | 572 | 475 | -97 |
| `bdos/ls` | 4,323 | 3,946 | -377 |
| `bdos/rm` | 4,073 | 3,710 | -363 |
| `bdos/texted` | 10,697 | 9,564 | -1,133 |
| `bdos/theodore` | 2,126 | 1,856 | -270 |
| `code/declarations` | 268 | 220 | -48 |
| `code/functions` | 188 | 162 | -26 |
| `code/funrec` | 205 | 193 | -12 |
| `code/stdmemtest` | 415 | 351 | -64 |
| `code/strings` | 330 | 284 | -46 |
| `module/bofw` | 7,241 | 6,483 | -758 |
| `module/pre` | 8,151 | 7,403 | -748 |
| `module/rdr` | 6,147 | 5,641 | -506 |

</details>
