# #214 variable access histogram (T1; re-measured in T2 after A6)

Measured on the branch build after T2 (A6, owner: at most 8 entries, and every BLINK table at most 80 % full for the BDOS.SYS link, after T4 moved BLINK's tables; entries call with `cal`, A3). The uses count both forms (5-byte and entry call), so the histogram and the D2 choice equal the measurement on origin/master 2c2e3c6 before #214. Re-run: `python3 docs/analysis/07-measurements/varaccess.py` from the repo root (or pass the root as an argument) after a full build; `--max-entries N` (default 8) and `--max-fill F` (default 0.80) set the caps.

# Variable access histogram and the short-form entry set (#214)

Measured by `docs/analysis/07-measurements/varaccess.py` on the current build. Re-run after a build: `python3 docs/analysis/07-measurements/varaccess.py` (repo root as the optional argument).

Programs measured (14): BASM, BASM2, BLINK, BDOS.SYS, bdos/calc, bdos/cat, bdos/cha, bdos/cp, bdos/format, bdos/helloworld, bdos/ls, bdos/rm, texted, bdos/theodore

## Shared routine sizes and entry cost

An entry is `mov a, k` (`xor a` for 0, also 2 bytes) plus a full copy of the shared routine, its ret included (the entry returns to the caller).

| variant | routine bytes (with ret) | entry cost (2 + routine) | saving per use |
|---|---|---|---|
| gt16 | 11 | 13 | 2 |
| gt8 | 10 | 12 | 2 |
| st16 | 15 | 17 | 2 |
| st8 | 8 | 10 | 2 |

Excluded hand-written modules (9 files, not compiler output): 55 accesses (long 55, short 0). Files: bdioa.basm, bdosa.basm, bdosha.basm, stda.basm, stdioa.basm, stdmema.basm, stringsa.basm, basm2a.basm, basma.basm.

## Histogram: offset to accesses

"all" counts every generated program module once (long and short forms separate); the named columns are the uses of that program (long + short).

### stackvar8gt16

| offset | all long | all short | BDOS.SYS | BLINK | BASM | BASM2 | texted |
|---|---|---|---|---|---|---|---|
| -29 | 1 | 0 | 0 | 0 | 0 | 1 | 0 |
| -27 | 16 | 0 | 0 | 0 | 0 | 16 | 0 |
| -25 | 1 | 0 | 0 | 0 | 0 | 1 | 0 |
| -23 | 24 | 0 | 2 | 0 | 0 | 22 | 0 |
| -22 | 4 | 0 | 0 | 0 | 1 | 0 | 3 |
| -21 | 7 | 0 | 0 | 0 | 0 | 5 | 1 |
| -20 | 24 | 0 | 0 | 0 | 21 | 0 | 3 |
| -19 | 12 | 0 | 0 | 0 | 0 | 5 | 7 |
| -18 | 27 | 0 | 0 | 0 | 19 | 3 | 5 |
| -17 | 53 | 0 | 14 | 1 | 21 | 11 | 6 |
| -16 | 40 | 0 | 0 | 3 | 26 | 11 | 0 |
| -15 | 56 | 0 | 18 | 22 | 0 | 12 | 4 |
| -14 | 69 | 0 | 16 | 2 | 33 | 5 | 4 |
| -13 | 68 | 0 | 13 | 19 | 3 | 18 | 5 |
| -12 | 68 | 0 | 11 | 10 | 21 | 5 | 28 |
| -11 | 87 | 0 | 28 | 14 | 4 | 21 | 4 |
| -10 | 132 | 0 | 16 | 22 | 39 | 43 | 40 |
| -9 | 146 | 0 | 17 | 36 | 42 | 42 | 5 |
| -8 | 183 | 0 | 10 | 44 | 67 | 46 | 49 |
| -7 | 208 | 0 | 18 | 24 | 81 | 70 | 17 |
| -6 | 220 | 0 | 28 | 59 | 64 | 48 | 51 |
| -5 | 202 | 0 | 20 | 43 | 59 | 60 | 23 |
| -4 | 262 | 0 | 33 | 56 | 122 | 107 | 47 |
| -3 | 145 | 0 | 19 | 55 | 56 | 44 | 20 |
| -2 | 0 | 325 | 50 | 66 | 128 | 80 | 50 |

Totals: long 2055, short 325.

### stackvar8gt8

| offset | all long | all short | BDOS.SYS | BLINK | BASM | BASM2 | texted |
|---|---|---|---|---|---|---|---|
| -22 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| -21 | 1 | 0 | 1 | 0 | 0 | 0 | 0 |
| -20 | 3 | 0 | 2 | 0 | 0 | 0 | 0 |
| -19 | 3 | 0 | 1 | 0 | 0 | 0 | 0 |
| -18 | 14 | 0 | 11 | 3 | 0 | 0 | 0 |
| -17 | 6 | 0 | 0 | 3 | 0 | 0 | 0 |
| -16 | 23 | 0 | 2 | 18 | 0 | 0 | 1 |
| -15 | 23 | 0 | 4 | 0 | 6 | 0 | 2 |
| -14 | 12 | 0 | 0 | 0 | 1 | 0 | 0 |
| -13 | 15 | 0 | 3 | 6 | 1 | 0 | 4 |
| -12 | 68 | 0 | 30 | 17 | 3 | 9 | 0 |
| -11 | 43 | 0 | 12 | 20 | 6 | 4 | 0 |
| -10 | 51 | 0 | 30 | 8 | 4 | 2 | 0 |
| -9 | 68 | 0 | 24 | 12 | 9 | 0 | 0 |
| -8 | 84 | 0 | 29 | 15 | 21 | 9 | 1 |
| -7 | 100 | 0 | 20 | 35 | 4 | 8 | 2 |
| -6 | 116 | 0 | 20 | 22 | 35 | 26 | 5 |
| -5 | 135 | 0 | 37 | 38 | 36 | 38 | 11 |
| -4 | 198 | 0 | 34 | 42 | 52 | 55 | 28 |
| -3 | 220 | 0 | 46 | 41 | 68 | 60 | 28 |
| -2 | 205 | 0 | 27 | 44 | 73 | 77 | 20 |
| -1 | 0 | 304 | 45 | 74 | 115 | 105 | 36 |

Totals: long 1389, short 304.

### stackvar8st16

| offset | all long | all short | BDOS.SYS | BLINK | BASM | BASM2 | texted |
|---|---|---|---|---|---|---|---|
| -21 | 1 | 0 | 0 | 0 | 0 | 1 | 0 |
| -19 | 1 | 0 | 0 | 0 | 0 | 1 | 0 |
| -18 | 1 | 0 | 0 | 0 | 1 | 0 | 0 |
| -17 | 15 | 0 | 4 | 0 | 6 | 4 | 1 |
| -16 | 12 | 0 | 0 | 1 | 6 | 5 | 0 |
| -15 | 11 | 0 | 5 | 1 | 0 | 4 | 1 |
| -14 | 11 | 0 | 3 | 1 | 5 | 1 | 1 |
| -13 | 19 | 0 | 4 | 3 | 0 | 5 | 0 |
| -12 | 23 | 0 | 3 | 6 | 9 | 2 | 6 |
| -11 | 18 | 0 | 8 | 1 | 0 | 7 | 1 |
| -10 | 33 | 0 | 4 | 9 | 16 | 5 | 11 |
| -9 | 32 | 0 | 5 | 9 | 2 | 7 | 2 |
| -8 | 37 | 0 | 4 | 11 | 8 | 4 | 13 |
| -7 | 69 | 0 | 25 | 10 | 8 | 11 | 2 |
| -6 | 63 | 0 | 13 | 20 | 9 | 5 | 23 |
| -5 | 71 | 0 | 9 | 20 | 18 | 15 | 10 |
| -4 | 76 | 0 | 16 | 23 | 19 | 14 | 22 |
| -3 | 59 | 0 | 10 | 18 | 15 | 13 | 8 |
| -2 | 160 | 0 | 39 | 39 | 61 | 44 | 35 |
| 0 | 0 | 1610 | 183 | 367 | 496 | 449 | 144 |
| 1 | 0 | 80 | 8 | 30 | 19 | 27 | 18 |
| 2 | 0 | 461 | 31 | 89 | 135 | 138 | 65 |
| 3 | 78 | 0 | 13 | 42 | 26 | 23 | 21 |
| 4 | 185 | 0 | 11 | 19 | 66 | 60 | 10 |
| 5 | 29 | 0 | 0 | 25 | 2 | 1 | 0 |
| 6 | 36 | 0 | 2 | 1 | 10 | 18 | 3 |
| 7 | 26 | 0 | 0 | 23 | 3 | 0 | 0 |
| 8 | 7 | 0 | 1 | 2 | 0 | 1 | 0 |
| 9 | 23 | 0 | 0 | 23 | 0 | 0 | 0 |
| 10 | 3 | 0 | 1 | 0 | 0 | 0 | 0 |
| 12 | 2 | 0 | 1 | 0 | 0 | 0 | 0 |
| 14 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |

Totals: long 1102, short 2151.

### stackvar8st8

| offset | all long | all short | BDOS.SYS | BLINK | BASM | BASM2 | texted |
|---|---|---|---|---|---|---|---|
| -20 | 2 | 0 | 2 | 0 | 0 | 0 | 0 |
| -19 | 1 | 0 | 1 | 0 | 0 | 0 | 0 |
| -18 | 2 | 0 | 1 | 0 | 0 | 0 | 0 |
| -17 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| -16 | 3 | 0 | 0 | 0 | 0 | 0 | 2 |
| -15 | 4 | 0 | 0 | 0 | 1 | 0 | 2 |
| -14 | 13 | 0 | 0 | 0 | 7 | 0 | 0 |
| -13 | 14 | 0 | 6 | 5 | 2 | 0 | 1 |
| -12 | 14 | 0 | 10 | 2 | 2 | 0 | 0 |
| -11 | 21 | 0 | 9 | 7 | 3 | 0 | 0 |
| -10 | 28 | 0 | 20 | 2 | 3 | 0 | 0 |
| -9 | 40 | 0 | 16 | 4 | 2 | 0 | 0 |
| -8 | 29 | 0 | 15 | 3 | 6 | 0 | 0 |
| -7 | 39 | 0 | 15 | 4 | 5 | 2 | 1 |
| -6 | 41 | 0 | 14 | 8 | 14 | 11 | 5 |
| -5 | 72 | 0 | 23 | 14 | 18 | 11 | 4 |
| -4 | 115 | 0 | 24 | 29 | 24 | 24 | 12 |
| -3 | 134 | 0 | 26 | 20 | 37 | 29 | 12 |
| -2 | 120 | 0 | 17 | 25 | 36 | 40 | 15 |
| -1 | 218 | 0 | 45 | 40 | 64 | 67 | 34 |
| 0 | 0 | 370 | 64 | 114 | 75 | 72 | 25 |
| 1 | 0 | 112 | 27 | 19 | 16 | 16 | 0 |
| 2 | 0 | 459 | 81 | 98 | 105 | 128 | 26 |
| 3 | 57 | 0 | 13 | 4 | 2 | 11 | 0 |
| 4 | 35 | 0 | 15 | 6 | 5 | 4 | 7 |
| 5 | 5 | 0 | 3 | 0 | 0 | 0 | 0 |
| 6 | 3 | 0 | 1 | 0 | 2 | 0 | 0 |
| 7 | 3 | 0 | 1 | 2 | 0 | 0 | 0 |
| 8 | 1 | 0 | 1 | 0 | 0 | 0 | 0 |
| 9 | 1 | 0 | 1 | 0 | 0 | 0 | 0 |
| 10 | 1 | 0 | 1 | 0 | 0 | 0 | 0 |

Totals: long 1017, short 941.

## D2 choice

| variant | range | entries | predicted net saving (bytes) |
|---|---|---|---|
| gt16 | [-2, -2] | 1 | 942 |
| gt8 | [-1, -1] | 1 | 1052 |
| st16 | [0, 2] | 3 | 5141 |
| st8 | [0, 2] | 3 | 2138 |

Total entries: 8 (uncapped choice 52; caps: BLINK tables at 80 % for the BDOS.SYS link, --max-entries 8). Predicted total net saving: 9273 bytes.

## BLINK tables of the BDOS.SYS link

Measured on the current build (runtime entries: gt16 [-2, -2], gt8 [-1, -1], st16 [0, 2], st8 [0, 2]):

| Table | Used (bytes) | Capacity (bytes) | Fill |
|---|---|---|---|
| `BL_MODS` | 480 (12 modules) | 680 | 71 % |
| `BL_SECS` | 1290 (129 sections) | 1700 | 76 % |
| `BL_SYMS` | 392 (196 symbols) | 512 | 77 % |
| `BL_LABS` | 828 (276 labels) | 1200 | 69 % |
| `BL_REFS` | 2104 (980 references, 24 relative fixes) | 2880 | 73 % |
| `BL_NAMES` | 2551 (131 names) | 3492 | 73 % |

Model of the current build's entry set (checks the model against the measurement):

| Table | Used (bytes) | Capacity (bytes) | Fill |
|---|---|---|---|
| `BL_MODS` | 480 (12 modules) | 680 | 71 % |
| `BL_SECS` | 1290 (129 sections) | 1700 | 76 % |
| `BL_SYMS` | 392 (196 symbols) | 512 | 77 % |
| `BL_LABS` | 828 (276 labels) | 1200 | 69 % |
| `BL_REFS` | 2104 (980 references, 24 relative fixes) | 2880 | 73 % |
| `BL_NAMES` | 2551 (131 names) | 3492 | 73 % |

Model of the D2 choice above:

| Table | Used (bytes) | Capacity (bytes) | Fill |
|---|---|---|---|
| `BL_MODS` | 480 (12 modules) | 680 | 71 % |
| `BL_SECS` | 1290 (129 sections) | 1700 | 76 % |
| `BL_SYMS` | 392 (196 symbols) | 512 | 77 % |
| `BL_LABS` | 828 (276 labels) | 1200 | 69 % |
| `BL_REFS` | 2104 (980 references, 24 relative fixes) | 2880 | 73 % |
| `BL_NAMES` | 2551 (131 names) | 3492 | 73 % |

Predicted saving per named program (bytes):

| program | gt16 | gt8 | st16 | st8 | total |
|---|---|---|---|---|---|
| BDOS.SYS | 87 | 78 | 393 | 314 | 872 |
| BLINK | 119 | 136 | 921 | 432 | 1608 |
| BASM | 243 | 218 | 1249 | 362 | 2072 |
| BASM2 | 147 | 198 | 1177 | 402 | 1924 |
| texted | 87 | 60 | 403 | 82 | 632 |

Note: the saving assumes each program links an entry only when it uses it, and ignores the shared routine staying in the long-form runtime (second order, see the script docstring).
