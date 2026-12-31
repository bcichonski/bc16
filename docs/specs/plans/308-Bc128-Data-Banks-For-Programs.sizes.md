# #308 TextEd sizes on bc128

Measured on 2026-12-31. The baseline uses `texted.b` from `origin/master`
(`38471da`) with the same compiler, runtime and shared library objects.
The current image comes from `./buildos && ./buildtools && ./buildapps && ./makedisc`
in `src/`. Bytes exclude sector padding.

| Image | origin/master | #308 | Change |
|---|---:|---:|---:|
| `TEXTED.PRG` bytes | 9,215 | 9,693 | +478 (+5.19%) |
| 128-byte sectors | 72 | 76 | +4 |

TextEd links the bank routines, manages its own line records and checks the
file size before saving. Its image ends at `__end = 0x65dd`, leaving 6,691 bytes
for the B stack below the window at `0x8000`. The image fits the 79-sector budget.

## Size log

The [CSV](../../../src/bc/code_size.csv) has 36 new rows. Only TextEd changes
in #308. The flat build (`bdos/texted`) is 9,699 bytes. The disc uses the
linked build (`prg/texted`). Its previous CSV entry was 9,071 bytes. Of the
622-byte difference, 144 bytes were already on `origin/master`.

#307 changed every program for the bc128 layout without recording sizes.
The other rows catch up with that change. The three module probes have new
hashes at the same sizes. The disc manifest replaces `prg/bdos` with
`prg/bdos128`, the 14,631-byte composite `BDOS.SYS` loaded at `0x0f00`.

The single `python3 scripts/code_size.py --record` run wrote no rows because
the composite image has component maps only. The recorder expects
`bdos128.map`. For this image, `measure_image` used the origin from
`bdosinst.map` after verifying that the image starts with `bdosinst.bin`.
The size and hash cover the entire image. The script's `measure_all` measured
the flat builds and probes. `measure_image` read the linked build outputs.
`compare` and `record` appended the changes once.
