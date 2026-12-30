# bcOS (ROM monitor)

Reference: `docs/04-bcos.md` has the boot sequence, commands and the full `os_metatab`
table. `bcos.md` holds the short notes and error codes.

## Build (from `src/`)

```bash
python3 bcos_rom.py      # -> bcos_v1_3_0.b81, bcos.map, bcos.lst (and the .o files)
# or ./buildos, which runs it and also rebuilds the bdos boot loader and shell
```

The ROM is linked from modules (G18, #252): `bcos.basm` is the `.org 0x0000` main file (vectors, `os_metacall`,
`os_metatab`, `os_bdiocall_slot`, `os_vartab`, the contract asserts) and names the modules by `#link`, in image order:
`bcoslib`, `bcostape`, `bcosmem`, `bcoscmd`, `bcosmon`. `src/bcos_rom.py` assembles each with `bc81asmc --obj`, links them
with `blink.py --rom` (asserts of `bcos.basm` checked at link) and checks that the flat assembly of the joined text
(`bcos_rom.joined_text()`, listed as `bcos.lst`) gives the same bytes. Tests that need the ROM text or the ROM use
`bcos_rom` (`joined_text()`, `build()` on a `copy_sources()` temp copy).

`bcos_v1_3_0.b81` is the ROM image that `./run` uses, and a build output: ignored by git, made by
`./buildos`. The objects, `bcos.map` and `bcos.lst` are build outputs and are ignored by git too. The older ROMs are gone
from the tree: the bc32 ROM (v1.1.1) ships in the `bc32-v1.0` release zip.

The sixth disc, `os128.bdd`, needs `--machine bc128`. `./makedisc` calls `./build128` last.
Its page 0 link uses `blink.py --rom --gc` to copy selected routines into bank 7 (D24).
Keep the `.sect` boundaries in `bcoslib`, `bcosmem` and `bcosmon`. The ROM itself keeps all sections.
For each new fixed address in `src/bdos/bdioh.h` from `0x0d80` through `0x5fff`, add an entry in
`src/bdos/bc128/layout.h` too. See [the BC128 layout](../../../docs/05-bdos.md#bc128-layout).

## Rules

- **`os_metatab` indices are an ABI.** The compiler runtime (`src/bc/bc_stdlib.py`), bdos
  (`bdosh.b` slot `0x37`; `bdos.b` `eject()` uses `0x2d`), the boot loader (`0x02`, `0x2e`) and the
  apps call by index.
  - Never reorder or remove entries. Append new ones in the free slots `0x35–0x36` (`0x34` is `os_version`, since 1.3) or after
    `0x37`.
  - Point retired routines at `os12_comperror`.
  - Keep the `; #NN:` comment above each routine equal to its real table index.
  - A version bump changes the banner, the header, the file name and `os_version` together (O6, G9).
- Slot `0x37` (`0x007a`) must stay empty in the ROM, because bdos fills it at boot.
  Legacy bdos writes `bdio_call` there. The 128 installer writes the common stub address there
  and the kernel puts `bdio_call` in bank 7's table.
  The fixed addresses `os_metacall = 0x0008` and `os_metatab = 0x000c` are hard-coded in
  `boot.basm` and `bdosh.b`, so code in front of them must not change size. `bcos.basm` asserts
  both addresses, so a move fails the ROM build.
- A label used by another file is `.global` where it is defined and `.extern` where it is used (add both when a routine
  starts calling into another module). Keep each module a TextEd file: at most 80 characters per line and at most 255
  sectors (aim 200); split a module that grows past that into another `bcos<word>.basm` and `#link` it in order.
  New code goes into the module where it belongs; the module order is the image order, so moving code changes the ROM.
- Each routine's header comment lists its IN/OUT registers. Callers rely on which
  registers are preserved, so update the header when the register use changes.
- The image ends (exclusive) at `0x0d3e`; its last byte is `0x0d3d` (`user_mem`). bdos variables start at `0x0d80`, so
  bcOS can grow only by about 66 bytes before bdos addresses have to move. `bcos.basm` asserts
  `user_mem <= 0x0d80` (checked by the link, `user_mem` is in `bcosmon.basm`), so a bigger image fails the ROM build
  instead of breaking bdos silently.
- The boot sequence (`os_init` → `os_boot`) loads track 0 sector 0 to `bdos_bootaddr`
  (`0x0e00`). That must match `.org` in `src/bdos/boot.basm`.
- The files have CRLF line endings. After an edit that should only touch comments, check that
  the output is unchanged: build before and after, then `cmp` the two `bcos_v1_3_0.b81` files.
- There is no "always" condition. Unconditional jumps set Z with `xor a` (where the flags are not
  already known), then use `jmr z, …` (±127 bytes) or `jrx z, :label` (any distance, 4 bytes).
  `mov csci, :label` + `jmp z, csci` is used only where the target is computed or the 8-byte
  `os_start` stub must keep its size.
