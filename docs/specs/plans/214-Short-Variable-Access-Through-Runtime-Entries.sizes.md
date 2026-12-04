# #214 code size: short variable access through runtime entries (8 entries)

Old = latest CSV row on origin/master before `--record` (the rows #211's report named as new); new = the row appended by `python3 scripts/code_size.py --record` after a clean full rebuild (`./buildos && ./buildtools && ./buildapps && ./buildasm && ./makedisc`, 2026-12-04). `git diff src/bc/code_size.csv` holds only the 37 appended rows of this build.

The set is `vg16_m2`, `vg8_m1`, `vs16_0..2`, `vs8_0..2` (8 entries; C21). BLINK's tables were moved down 0x200 (T4) to hold them under 80 % for the BDOS.SYS link.

| Program | CSV row used | Old (bytes) | New (bytes) | Change (bytes) | Change (%) |
| :--- | :--- | ---: | ---: | ---: | ---: |
| BDOS.SYS | `prg/bdos` | 16799 | 15959 | -840 | -5.0 % |
| BLINK | `bcc64/blink` (no `prg/blink` row exists) | 23552 | 22092 | -1460 | -6.2 % |
| BASM | `prg/basm` | 28626 | 26788 | -1838 | -6.4 % |
| BASM2 | `prg/basm2` | 25340 | 23768 | -1572 | -6.2 % |
| texted | `prg/texted` | 11619 | 11053 | -566 | -4.9 % |

Total over all 37 programs in the CSV: 296348 -> 281182 bytes (-15166, -5.1 %).

## Variants tried

| Set | Total saving (37 programs) | Result |
| :--- | ---: | :--- |
| 52 entries (-20..+4, cap 64) | -28,552 B | BLINK on the BC64 cannot link BDOS.SYS (`too many relative jumps`; tables full) |
| 2 entries, every BLINK table at most 80 %, tables unmoved | -8,531 B | links; figure from the T2 verification, not re-measured here |
| 8 entries, BLINK tables moved 0x200 (shipped) | -15,166 B | links, every table at most 80 % |

Full set: #220 (the linker provides the entries, no BLINK table cost, then widen the set).

## Predicted against actual

T1's D2 choice for the shipped set (`varaccess.py`) predicted 9,273 B over the 14 measured programs (the five above plus calc, cat, cha, cp, format, helloworld, ls, rm, theodore). The actual saving over the same 14 linked programs (`prg/*` rows and `bcc64/blink`) is 7,552 B (81 %). For the five big programs: predicted 7,108 B, actual 6,276 B. The prediction ignores the long-form `stackvar8*` routines that stay linked wherever one 5-byte access is left (second order, noted in the script). The other 23 rows (flat host builds, shared modules) add 7,614 B to the 15,166 B total.

## Programs that grew

Small programs that use each entry only a few times, below break-even (an entry costs 10-17 B, a use saves 2 B):

| Program | Old | New | Change |
| :--- | ---: | ---: | ---: |
| `prg/helloworld` (and flat `bdos/helloworld`) | 498 | 536 | +38 |
| `code/functions` | 180 | 188 | +8 |
| `code/stdmemtest` | 407 | 415 | +8 |
| `bdos/fddtest` | 418 | 424 | +6 |

## The BDOS.SYS link: BLINK table fill

Measured by the fill model of `varaccess.py` on this build (also in docs/06, "The BDOS.SYS link and the tables"); the owner's limit is 80 % per table.

| Table | Used (bytes) | Capacity (bytes) | Fill |
| :--- | ---: | ---: | ---: |
| `BL_MODS` | 480 (12 modules) | 680 | 71 % |
| `BL_SECS` | 1290 (129 sections) | 1700 | 76 % |
| `BL_SYMS` | 392 (196 symbols) | 512 | 77 % |
| `BL_LABS` | 828 (276 labels) | 1200 | 69 % |
| `BL_REFS` | 2104 (980 references, 24 relative fixes) | 2880 | 73 % |
| `BL_NAMES` | 2551 (131 names) | 3492 | 73 % |

## Speed

A short access runs the same instructions as the 5-byte form: the `mov a, enc(k)` moved from the caller into the entry, and the entry holds a copy of the shared routine body with its own `ret` (no jump, no extra call level; D1 as amended by A1). So the executed-instruction count is unchanged by design. It was not measured: the emulator (`src/bc64.py`) only has `--max-instructions` as a stop limit and prints no executed-instruction count.

## Deviation from the issue's AC 2

The set was chosen after #211 only; #212 is still open. The table (`SHORT_VAR_ENTRIES`) and `docs/analysis/07-measurements/varaccess.py` make the retune a re-run (C21).

## What is left in the 5-byte form

Re-run of `python3 docs/analysis/07-measurements/varaccess.py` after the change (all 14 programs; long = 5-byte form, short = entry call):

| variant | long (5 B) | short (entry) | total accesses |
| :--- | ---: | ---: | ---: |
| gt16 | 2055 | 325 | 2380 |
| gt8 | 1389 | 304 | 1693 |
| st16 | 1102 | 2151 | 3253 |
| st8 | 1017 | 941 | 1958 |

The D2 choice it prints is the shipped set (uncapped choice: 52 entries). Every access at an offset of the set is short; what remains is outside it. 55 accesses in the 9 hand-written `.basm` modules are not compiler output and stay as they are. Widening the set is #220.
