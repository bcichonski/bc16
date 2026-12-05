# #213 code size: conditions branch on the CPU flags

Old = latest CSV row on master before `--record` (the 2026-12-04 rows); new = the row appended by `python3 scripts/code_size.py --record` after a clean full rebuild (`./buildos && ./buildtools && ./buildapps && ./makedisc`, 2026-12-05). `git diff src/bc/code_size.csv` holds only the 33 appended rows of this build.

| Program | CSV row used | Old (bytes) | New (bytes) | Change (bytes) | Change (%) |
| :--- | :--- | ---: | ---: | ---: | ---: |
| BDOS.SYS | `prg/bdos` | 15575 | 14291 | -1284 | -8.2 % |
| BLINK | `bcc64/blink` (no `prg/blink` row exists) | 21368 | 19990 | -1378 | -6.4 % |
| BASM | `prg/basm` | 26084 | 24378 | -1706 | -6.5 % |
| BASM2 | `prg/basm2` | 23100 | 21499 | -1601 | -6.9 % |
| texted | `prg/texted` | 10829 | 10280 | -549 | -5.1 % |

Total over all 33 programs in the CSV: 273127 -> 254901 bytes (-18226, -6.7 %). No program grew except where noted below; `prg/helloworld` 528 -> 524 and `code/funrec`, `code/stdmemtest` kept their size.

Flat host builds of the same programs (`bdos/*`, `bcc64/*`, `module/*`) shrink by the same amounts (for example `bdos/bdos` 14297, `bcc64/basm` 24384).

## The BDOS.SYS link: BLINK table fill

Measured by the fill model of `docs/analysis/07-measurements/varaccess.py` on this build (docs/06, "The BDOS.SYS link and the tables"); the owner's limit is 80 % per table. Fewer `cal :eq16|gt16|gteq16` references, so `BL_SYMS` and `BL_REFS` drop; the other tables are unchanged.

| Table | Before (#214 build) | After | Capacity (bytes) |
| :--- | ---: | ---: | ---: |
| `BL_MODS` | 71 % | 71 % | 680 |
| `BL_SECS` | 76 % | 76 % | 1700 |
| `BL_SYMS` | 77 % (392 B, 196 symbols) | 75 % (386 B, 193 symbols) | 512 |
| `BL_LABS` | 69 % | 69 % | 1200 |
| `BL_REFS` | 73 % (2104 B, 980 references) | 71 % (2046 B, 951 references) | 2880 |
| `BL_NAMES` | 73 % | 73 % | 3492 |

Every table is at most 80 %. `test_e2e_bcc64_blink_bdos` passes (1 test, OK).
