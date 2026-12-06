# bcOS: analysis

Reference: [../04-bcos.md](../04-bcos.md). Decisions: O1–O5, G1, G7 in
[../specs/memory/design-decisions.md](../specs/memory/design-decisions.md).

## Current state

- bcOS 1.2 (20241102): about 1,570 lines of assembly, a 3,435-byte image at `0x0000`. It
  holds the monitor (single-letter commands), terminal and tape routines, hex parsing,
  comparisons, the FDD boot hand-off, and the `os_metacall` system-call table (56 slots).
- It's stable and does its job; the most recent change was adopting the bc8183
  instructions (1.2).
- The comment numbering of the table was fixed and documented in this session.

## Development direction (roadmap)

- History: 1.1 took over routines from the B compiler runtime; 1.2 adopted the bc8183
  instructions. The README lists no further bcOS items.
- Implied by other items:
  - **display device** support (a "monitor": print routines would gain a second output);
  - **bigger discs** (item 7): the boot hand-off reads track 0 sector 0 only, which is
    unaffected;
  - possibly a **version query** so bdos and apps can check compatibility.
- Principle O1: the ROM stays minimal, and features go to bdos or libraries.

## Problems

| # | Problem | Evidence | Impact | Issue |
|---|---|---|---|---|
| 1 | **71 bytes of headroom after #31** (was 21) | the image ends at `0x0d39` (was `0x0d6b`); bdio variables start at `0x0d80` (`bdioh.b`) | a sizeable new routine still forces bdos addresses and every program to move | #30, #31 |
| 2 | No build-time check of the fixed addresses | `os_metacall` (`0x0008`) and the table at `0x000c` are hard-coded in `boot.basm`, `bdosh.b` and `bc_stdlib.py` | a code change in front of them breaks every caller silently | #30 |
| 3 | Duplicated code with the compiler runtime | `printhex*`, `poke16`/`peek16`, `readstr`, `nextword`, `upchar`, `str_cpy`, `strncpy`, `gt16`/`gteq16`/`eq16`, `mfill` exist both in the ROM and in `bc_stdlib.py` | wasted RAM in every program; two implementations to keep in sync | #33, #34 |
| 4 | ~~Odd register load in the dispatcher~~ (fixed) | was `.mv dsci, :var_promptbuf` in the `s/l/r/e` command paths (sets `DS`+`CI`); now `.mv dsdi` | was only correct because `DS:DI` already pointed at the buffer | #32 |
| 5 | Tape-only monitor storage | `s`/`l` use the tape; disc access needs bdos | fine by design, but there's no way to load a disc sector from the monitor for recovery | |
| 6 | Cryptic errors | `error 03` without text | needs the docs at hand | |
| 7 | ROM isn't write-protected | the emulator loads it into RAM | a stray write can corrupt the OS until a restart | #36 |

## Proposals

### Next steps

1. **Contract asserts** (Done (#30), with an extra `:os_vartab` assert; needs `.assert` in the assembler, #8, see
   [02-assembler.md](02-assembler.md)):
   - `:os_metacall = 0x0008`
   - `:os_metatab = 0x000c`
   - `:os_bdiocall_slot = 0x007a` (a new label in front of slot `0x37`)
   - `:os_vartab = 0x007c` (added in #30, guards the table length)
   - `:user_mem <= 0x0d80`

   This turns the headroom problem into a build error instead of a crash.
2. ~~**Win back bytes without moving the memory map** (#31)~~ Done (#31): 11 long jumps became `jmr z` / `jrx z` (after `xor a` where the flags are not known), and the `recorder ` message prefix is shared. `user_mem` went from `0x0d6a` to `0x0d38` (image end `0x0d39`), so the headroom grew from 21 to 71 bytes (50 saved: 44 from jumps, 6 from strings). Sharing the `load error bad ` prefix saved nothing, so it was not done. The 8-byte `os_start` stub, `os_metacall` (`0x0008`), `os_metatab` (`0x000c`), slot `0x37` (`0x007a`) and `os_vartab` (`0x007c`) did not move; the `bcos.basm` asserts (#30) check them at build time.
3. ~~**Fix `.mv dsci`** → `.mv dsdi` (#32), and check that the binary changes only there.~~ Done (#32): the ROM differs from master in those four bytes only.

### Improvements

4. **Where the shared routines live** (O1). The options were:
   - (a) the compiler runtime calls the ROM through `os_metacall` (smaller programs, slower
     calls), or
   - (b) the ROM drops routines only the monitor needs.

   **Decided: (a)** (#33). The hot paths (`poke16`/`peek16`, comparisons) are settled
   separately by a spike (#34): ROM call, private copy or inline sequence.
5. **Version query call** (#35) in a free slot (`0x34`; `0x34`–`0x36` are free): it returns
   the bcOS version in `csci`.
   bdos can check it at boot and print a clear message instead of failing obscurely.
6. **Monitor command `b`** to rerun `os_boot` (slot `0x2b` exists, but no command does
   this). Useful after inserting a disc.
7. **Display device support**, when the emulator gets one: route `print_*` through one
   output routine and choose printer vs screen with a variable. Do it after the space
   problem is solved.
8. **Optional ROM write protection** in the emulator (#36; a memory region flag), off by
   default, to catch wild writes during development. It must leave slot `0x37` and the
   bcOS variables writable, since they are written at run time.

## Modernisation verdict

**No modernisation.** bcOS is meant to be period-style hand-written assembly. Improve it
through the assembler (asserts, listings) and through careful byte recovery. The strategic
question of item 4 (who owns the shared routines) is now decided: (a), the ROM (#33, with
the hot paths in #34). Recover bytes (#31) before adding any new ROM feature such as the
version call (#35), because the 21-byte limit leaves no room otherwise.
