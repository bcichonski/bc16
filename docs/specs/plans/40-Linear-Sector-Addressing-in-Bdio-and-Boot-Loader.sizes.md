# #40 Linear sector addressing — build sizes

Measured file lengths in bytes from the full default 128 × 16 builds. Paths are relative
to `src/`. Changes are relative to the supplied `origin/master` build.

| Image | File | Master | #40 | Bytes changed | Change |
|---|---|---:|---:|---:|---:|
| Kernel | `bdos/bdos.prg` | 13,223 | 12,233 | -990 | -7.49% |
| BDOS.SYS | `build/bdos128/bdos128.prg` | 14,631 | 13,641 | -990 | -6.77% |
| format.prg | `bdos/format.prg` | 7,079 | 6,611 | -468 | -6.61% |
| BLINK (blink.prg) | `build/asm/blink.prg` | 17,866 | 17,806 | -60 | -0.34% |

Both kernels start at `0x0280`. In `bdos/bdos.map`, `__end` moved from `0x3627`
to `0x3249`. The complete `BDOS.SYS` includes the installer, common code and page 0.
Its unpadded length fell from 115 to 107 sectors. The last sector byte at offset
`0x3d` in `os.bdd` changed from `0x92` to `0x8a`. The catalog still reserves 160 sectors.

Only `test_e2e_geometry` built and booted an 80 × 32 system in the emulator. No shipped
disc uses that geometry. These measurements cover the default builds only. No boot
timings or 80 × 32 binary sizes were measured here.

`python3 scripts/code_size.py --record` appended 21 rows to `src/bc/code_size.csv`.
The linked images match the table above. `prg/bdos128` covers all 13,641 bytes of
`BDOS.SYS` and takes its start address (`0x0f00`) from `bdosinst.map` after the tool
checks the installer bytes. `prg/format` is 6,611 bytes. The flat builds of the
kernel, `format` and BLINK shrank by 990, 468 and 60 bytes respectively. The other
16 rows have new hashes at unchanged sizes.

## After the merge with #367 (2027-01-02)

#367 grew BLINK on master. The table above compares the builds before that merge. On the merged tree
`blink.prg` is 20,843 bytes against 20,903 on master (-60, -0.29%) and ends at `0x916b`. The kernel,
`BDOS.SYS` and `format.prg` keep the #40 sizes above. `bcc.bdd` has 818 free sectors, as on master.
`code_size.py --record` appended 7 rows for the merged build.
