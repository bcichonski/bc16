# Amendment requests — #166

## A1 — 2026-12-05 — requested by owner (mid-run note)
missing-task — a full `format` must put `BDOS.SYS` where the boot loader reads it (sectors 0x20..0xbf = 02/00..0B/0F, the system layout of `mkdisc`), not at bdio's free gap (0C/00); owner: "boot must stay at place!" — evidence: probe session `format b:` + `ls -a b:` shows `BDOS    .SYS SR-- 5000 0C 00 A0`; `src/bdos/boot.basm` reads sectors 0x20..0xbf fixed; `bdioh.h` `BDIO_DISC_BDOSFIRSTSECT 0x20` / `BDIO_DISC_BDOSLASTSECT 0xbf`.
