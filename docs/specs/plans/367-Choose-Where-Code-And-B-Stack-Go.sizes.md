# #367 Byte-identity proof and sizes

Measured on 2026-12-31.

## Byte identity (AC 4)

Two copies of the base commit `d5c4432` were made with `git archive` outside the checkout.
Copy A is untouched. Copy B has only the host tools of this branch: `src/bof.py`,
`src/blink.py`, `src/bc/*.py` and `src/bc81asmc/*.py`. Both ran
`./buildos && ./buildtools && ./buildapps && ./makedisc` in their own `src/`, at the same time.

A script walked both trees (without `__pycache__`) and compared every file byte for byte. The
seven overlaid host files were left out because they differ by design.

*   Files compared: **880**. Files on one side only: **0**. Files that differ: **0**.
*   The 880 files hold the ROM, boot sector, all `.o` and `.prg` files, `BDOS.SYS`
    (`build/bdos128/bdos128.prg`), maps, listings, generated `.basm` files and all five disc images.
    No file needed an exception: no generated text file carries a path or a time.

The branch's own build (the checkout, all sources of the branch) was compared with copy A on the
170 build outputs of the kinds `.prg .o .map .bdd .bin .btap .sector .b81 .lst .obj.basm`.
Everything outside `src/bcc64/` is equal, including `bdos/*.prg`, `os.bdd`, `utils.bdd` and
`work.bdd`. The only differences are the outputs of the sources this story changes
(`build/asm/` files of basm, basm2, bcc, bcc3, blink, bofw, pre, and the discs `basm.bdd`
and `bcc.bdd` that hold them). `bcc2.prg` and `basm2` objects are equal.

## The six tools

Room is the distance from the image end to `#heap` (the limit of each tool).

| Tool | Bytes before | Bytes after | End before | End after | Room before | Room after |
|---|---:|---:|---:|---:|---:|---:|
| BASM | 26,134 | 26,228 | 0xa616 | 0xa674 | 6,634 | 6,540 |
| BASM2 | 22,207 | 22,207 | 0x96bf | 0x96bf | 10,561 | 10,561 |
| BCC | 20,244 | 20,338 | 0x8f14 | 0x8f72 | 6,380 | 6,286 |
| BCC2 | 18,858 | 18,858 | 0x89aa | 0x89aa | 11,862 | 11,862 |
| BCC3 | 18,978 | 19,030 | 0x8a22 | 0x8a56 | 9,694 | 9,642 |
| BLINK | 17,866 | 20,903 | 0x85ca | 0x91a7 | 3,638 | 601 |

BLINK ends at 0x91a7, 601 bytes below `#heap 0x9400`. BASM2 and BCC2 are unchanged in size.
BASM2 differs in content (shared modules); BCC2 is byte-identical.

## Size log

`python3 scripts/code_size.py --record` appended 9 rows to
[the CSV](../../../src/bc/code_size.csv): `bcc64/basm`, `bcc64/basm2`, `bcc64/bcc`,
`bcc64/bcc3`, `bcc64/blink`, `module/bofw`, `module/pre`, `prg/basm`, `prg/basm2`. No other row
changed. `prg/bcc`, `prg/bcc3` and `prg/blink` have no row because no manifest the script reads
(`disc`, `utils`, `basm`) names them. Flat `bcc64/*` sizes are 6 bytes larger than the linked
`prg/*` sizes of the same program for every tool; the table uses the linked sizes, so the CSV rows differ from the table
above only by that difference.

The script cannot read the composite `BDOS.SYS` (it expects `bdos128.map`; known since #307).
The record run used the method of
[#308](308-Bc128-Data-Banks-For-Programs.sizes.md): a driver outside the repo replaced
`measure_image` so that, when `bdos128.map` is missing, it takes the origin from `bdosinst.map`
after checking that the image starts with `bdosinst.bin` (it does). `scripts/code_size.py` is
unchanged. `prg/bdos128` gave no new row (unchanged). `python3 scripts/check_memory_map.py`
passes (16 maps).
