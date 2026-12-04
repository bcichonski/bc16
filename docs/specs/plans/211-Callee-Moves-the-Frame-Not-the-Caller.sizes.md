# #211 code size: callee moves the frame (ABI v2)

Old = latest CSV row before `--record`; new = the row appended by `python3 scripts/code_size.py --record` after a clean full rebuild (2026-12-04).

| Program | CSV row used | Old (bytes) | New (bytes) | Change (bytes) | Change (%) |
| :--- | :--- | ---: | ---: | ---: | ---: |
| BDOS.SYS | `prg/bdos` | 19009 | 16799 | -2210 | -11.6 % |
| BLINK | `bcc64/blink` (no `prg/blink` row exists) | 27217 | 23552 | -3665 | -13.5 % |
| BASM | `prg/basm` | 32371 | 28626 | -3745 | -11.6 % |
| BASM2 | `prg/basm2` | 28745 | 25340 | -3405 | -11.8 % |
| texted | `prg/texted` | 12869 | 11619 | -1250 | -9.7 % |

Total over all 37 programs in the CSV: 331653 -> 296348 bytes (-35305, -10.6 %).
