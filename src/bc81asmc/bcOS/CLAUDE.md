# bcOS (ROM monitor)

Reference: `docs/04-bcos.md` has the boot sequence, commands and the full `os_metatab`
table. `bcos.md` holds the short notes and error codes.

## Build (from `src/`)

```bash
python3 bc81asmc/bc81asmc.py --verbose bc81asmc/bcOS/bcos.basm             # -> bcos.btap
python3 ftool.py btap2bin bc81asmc/bcOS/bcos.btap bc81asmc/bcOS/bcos_v1_2_0.b81
# or ./buildos, which also rebuilds the bdos boot loader and shell
```

`bcos_v1_2_0.b81` is the ROM image that `./run` uses, and a build output: ignored by git, made by
`./buildos`. `bcos.btap` is a build output and is ignored by git too. The older ROMs are gone
from the tree: the bc32 ROM (v1.1.1) ships in the `bc32-v1.0` release zip.

## Rules

- **`os_metatab` indices are an ABI.** The compiler runtime (`src/bc/bc_stdlib.py`), bdos
  (`bdosh.b` slot `0x37`; `bdos.b` `eject()` uses `0x2d`), the boot loader (`0x02`, `0x2e`) and the
  apps call by index.
  - Never reorder or remove entries. Append new ones in the free slots `0x34–0x36` or after
    `0x37`.
  - Point retired routines at `os12_comperror`.
  - Keep the `; #NN:` comment above each routine equal to its real table index.
- Slot `0x37` (`0x007a`) must stay empty in the ROM, because bdos writes `bdio_call` there.
  The fixed addresses `os_metacall = 0x0008` and `os_metatab = 0x000c` are hard-coded in
  `boot.basm` and `bdosh.b`, so code in front of them must not change size. `bcos.basm` asserts
  both addresses, so a move fails the ROM build.
- Each routine's header comment lists its IN/OUT registers. Callers rely on which
  registers are preserved, so update the header when the register use changes.
- The image ends at `0x0d39` (`user_mem` is `0x0d38`). bdos variables start at `0x0d80`, so
  bcOS can grow only by about 70 bytes before bdos addresses have to move. `bcos.basm` asserts
  `user_mem <= 0x0d80`, so a bigger image fails the ROM build instead of breaking bdos silently.
- The boot sequence (`os_init` → `os_boot`) loads track 0 sector 0 to `bdos_bootaddr`
  (`0x0e00`). That must match `.org` in `src/bdos/boot.basm`.
- The file has CRLF line endings. After an edit that should only touch comments, check that
  the output is unchanged: assemble before and after, then `cmp` the two `.btap` files.
- There is no "always" condition. Unconditional jumps set Z with `xor a` (where the flags are not
  already known), then use `jmr z, …` (±127 bytes) or `jrx z, :label` (any distance, 4 bytes).
  `.mv csci, :label` + `jmp z, csci` is used only where the target is computed or the 8-byte
  `os_start` stub must keep its size.
