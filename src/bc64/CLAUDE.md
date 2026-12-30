# Emulator (bc64+ and bc128 / bc8186, bc64 / bc8183)

Reference: `docs/01-emulator.md`. The entry point is `src/bc64.py`, the console front end: it parses
the options, runs the machine and dumps the CPU’s 64 KB view to `bc64.dmp` on halt. The machine is in
`src/bc64/bc64_machine.py`: it wires the bus, loads the ROM image at `0x0000` and runs the CPU. The browser-side
machine is `src/bc64/bc64_web.py` (stdlib only: slices, `wait` on the keyboard, prompt detection; E19; a stop address and `inspect_cpu` for the CPU window, E21). `bc818x_disasm.py` decodes one instruction from the ISA table. The tests
live in `src/bc64/tests/` (`src/tests/test_ftool.py` for `ftool.py`).

## Commands (from `src/`)

```bash
python3 -m unittest discover -s bc64/tests -t . -p "test_*.py"     # emulator package tests (all suites: ../run_tests.py)
python3 -m unittest bc64.tests.test_cpu.CpuTests.test_CLC16_opcodes   # a single test
python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 [d]                # run; "d" (any 2nd arg) = per-instruction trace
bc64 bc81asmc/bcOS/bcos_v1_3_0.b81 [d]                           # same via the console command (`pip install -e .`), any directory
python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --machine bc64     # bc64 release discs only
printf 'ls\nhellowrd\nexit\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --disk-a os.bdd --output out.txt   # headless (keys from stdin); use a copy of os.bdd; ROM and os.bdd come from the build
```

The default `bc64+` runs the built discs and owns the e2e goldens. All three profiles run the ROM and boot loader.
`--machine bc128` runs the built discs with the bc8186 and the chip at its reset mapping (E23).
On `bc64`, the first bc8186 instruction of the built BDOS.SYS stops the CPU (G20).

`--stack-marks FILE` writes session marks as JSON for `scripts/measurements/stack_depths.py` (E22, #304).

The trace costs much time: with it on (the `d` argument) the CPU writes and flushes the registers after every
instruction, about 34,000 instructions/s as measured for #303, against about 1.3 M without it.

`src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py` checks the CPU against the assembler for every opcode form.
Known bugs are `expectedFailure` tests that name their issue; they show as expected failures,
not failures. See `docs/01-emulator.md`, Known quirks.

## End-to-end (smoke) tests

`src/tests/test_bc64_smoke.py` boots bdos headless on a temp copy of the freshly built `src/os.bdd`. Its
byte-exact test compares the session with `smoke_transcript.txt`, and the live test checks only a few
markers. `os.bdd` and the ROM are not committed: build first (`cd src && ./buildos && ./buildtools &&
./buildapps && ./makedisc`); `python3 run_tests.py` does that for the e2e suite unless `--no-build`.
After an intended change in bcOS, bdos or the emulator, regenerate the transcript and the e2e goldens from
the repo root with `python3 run_tests.py --update-golden < /dev/null`. It builds first (add `--no-build` to
skip the build) and runs the e2e suite with `BC64_UPDATE_GOLDEN=1`, which also rewrites `smoke_transcript.txt`.
Check the diff of `src/bc64/testdata/` by eye: it should show only the intended changes, then run
`python3 run_tests.py` and commit the changed files. The transcript is stored with `DISC_MASKS` applied, so it
holds no disc positions (see `docs/01-emulator.md`, "Masks and derived positions"). The session runs on a temp
copy, so `os.bdd` itself is never written by the emulator. CI runs `e2e-happy` on PRs (including
`test_e2e_machine_profiles`) and `e2e (<area>)` for affected areas on master pushes. Nightly and manual
runs cover every area and add `e2e-bc128` for the full tier on `bc128` without regenerating goldens.
These jobs check the fresh outputs against the goldens and require a clean tree. Tests that boot the real ROM
are in `src/tests/test_e2e_rom.py`.

## End-to-end scenarios

The e2e modules boot the emulator headless and compare the printer output with goldens:
`src/tests/test_e2e_bcos.py` (monitor, `--no-floppy`), `src/tests/test_e2e_bdos.py` (shell on a temp copy
of the built `os.bdd`), `src/tests/test_e2e_toolchain.py` (B program to disc and run, on a copy of `os.bdd`)
and `src/tests/test_e2e_harness.py` (harness self-tests). `src/tests/test_e2e_layout_shift.py` boots the same
scenarios on a disc with a grown program, so a size change in a system-disc program is proven harmless. The
harness is `src/tests/e2e_harness.py`, a plain module and not a test. Scripts and goldens are in
`src/bc64/testdata/e2e/` (`<scenario>.in.txt`, `<scenario>.golden.txt`). Regenerate all of them with
`python3 run_tests.py --update-golden` (see above), or one module with `BC64_UPDATE_GOLDEN=1`, e.g.
`cd src && BC64_UPDATE_GOLDEN=1 python3 -m unittest tests.test_e2e_bdos`, then review the diff. Goldens of
bdos sessions that load system-disc programs are compared under `DISC_MASKS` and never pin a track, sector or
length. Scripts
must not use `q` or a bad-argument command followed by more commands. `q` ends the session with
`fatal error F0 at FF0C` and a bcOS `KIL` (exit 0); a bad-argument command such as `d 00` ends it with an
empty-stack `RET` stop (exit 0, a stderr line). Either one may only be the last command. There are no known failures now. Known bugs are `expectedFailure` tests that name their issue;
see `docs/01-emulator.md`.

## How it works

- `bc818x_cpu.py` decodes on the **full first byte** (#303, E3): `create_instructions` builds a 256-entry table from
  `make_<NAME>(low)`; `instructions` is its 16-entry view by high nibble. Sub-operations are in the following bytes.
  `CLC` with low nibble `F` is the bc8183 16-bit ALU (group `A` arithmetic, group `B` binary).
- The CPU works on plain ints: the list `cells` (registers, then the flag bits). `Register`/`FlagsRegister` are views
  for tests and tools. Conditions test the flag bits, not `F`. `membus.mem` and `cells` are bound into the handlers and
  may not be replaced after the CPU is built.
- Handlers fetch inline: read from `code` at PC + n, move PC once, leave the next byte in `nextbyte`. `mov #pair, r`
  prefetches before its store, other writers after. `run_fast` runs unless the trace is on or `run_next_opcode` is
  replaced (`run_traced`). Check a behaviour-neutral change with `scripts/measurements/cpu_digest.py`.
- The bc8186 (experiment A, #215, G21) adds the registers `ei xi es xs` (`2 3 6 7`), the pairs `esei xsxi` and the frame
  instructions `E3`-`E6` (`run_frame`, `frame_*` in `bc818x_cpu.py`, off the `jrx` path; the tables of the miss paths are
  built in `create_register_tables`). A bc8183 stops cleanly on them (`foreign_register_stop`). Keep a bc8183 program's
  hot path free of any new check; the frame tests are `tests/test_cpu_frame.py` and `tests/test_cpu_bc8186_registers.py`.
- bc8186 block instructions (`E8`–`EA`, #302, G24) use `block_ops` off the same `jrx` path. Execute one byte
  per step, updating the pairs only after the write. Fetch again at the same PC while `esei` is nonzero.
  Count zero only advances PC. See `tests/test_cpu_block.py` for stops, resumption and web slices.
- The registers are 8-bit and addressed by number (`A=1, CI=4, DI=5, CS=8, DS=9, F=B,
  SI=C, SS=D, PC=F`). Memory is reached only through pairs (`get_addr`). 16-bit ALU results
  are written back via `alu_setval16`.
- The CPU stack is **tagged**: a `PSH` frame is `0x10` plus the value (2 bytes); a `CAL`
  frame is `0xC0` plus the return address (3 bytes). `RET` reads the tag, so two push frames
  on top work as an indirect jump. A single push frame (or an unknown tag) on top stops the CPU at `RET`, like `KIL`. `print_cpu_stack` relies on the tags.
- Relative offsets (`JMR` 7-bit, `JRX`/`CLR` 15-bit) are **sign-magnitude**.
- Devices in `bc64_io.py` subclass `IODevice`: they set `io_port` and implement
  `read_byte()`/`write_byte()`, and are registered on `IOBus` in `bc64_machine.py`. The ports are:
  - `0x0` keyboard
  - `0x1` printer
  - `0x2` tape
  - `0x3` clock
  - `0x4` memory bus chip, slots 2 and 3 (`bc128` only, reset `0x23`)
  - `0x5` random generator
  - `0x6` memory bus chip, slots 0 and 1 (`bc128` only, reset `0x01`)
  - `0x8` floppy (`FloppyDriveV1`; with `--no-floppy`, `NoFloppyDrive` reads `0x00` and ignores writes)

  The floppy uses CPU addresses for DMA. On `bc128` two `MemoryBusPort` instances share a `BankedMemBus`.
  Its eight 16 KB banks map into four slots. Keep the bound window object when remapping. Use
  `read_bank` for live data, since a mapped bank's backing store can be stale.
- All host access (console, files, logging) goes through `bc64_env.Environment`. Keep
  devices free of direct `open`/`print` calls.
- `bc64_env.ScriptedEnvironment` is the headless environment. `bc64.py` (`make_env`) picks it when
  any headless option is given (`--no-floppy` is one) or stdin is not a terminal. It answers `Disk A/B name:` from
  `--disk-a`/`--disk-b` without reading input, reads keys from the input with each line ending
  as one CR, raises `EndOfInput` at the end (caught in `main`, exit 0), resolves `.btap` names in
  `--tape-dir`, and copies printer bytes to `--output`. The console `Environment` is unchanged.

## Rules

- **Only the keyboard may defer host input.** `bc64_web.py` stops the run when `WebEnvironment.get_char`
  raises `NeedInput`; any other device that needs host input must complete synchronously, and the guard
  raises if another port defers (E19). Media come from the host (E18).
- **Opcode or encoding changes are made in `src/bc818x_isa.py` only** (the assembler imports it too; G14), and
  documented in `README.md` / `docs/02-assembler.md`. Add a test for any new opcode to `tests/test_cpu_alu.py` or `tests/test_cpu_control.py`, and
  extend `src/bc81asmc/tests/bc81asmc_opcode_agreement_tests.py` so the assembler and the CPU agree on it, and the
  ISA form-table and source-guard tests.
- Port numbers, FDD commands and status codes are part of bcOS and bdos code
  (`bcos.basm`, `bdioh.b`); changing them breaks booting.
- The CPU sees 65,536 bytes (`MEMORY_SIZE = 0x10000`, `STACK_TOP = 0xfffe`). RAM is flat on `bc64`
  and `bc64+`. After the ROM load, `Bc64.write_top_kil()` writes `KIL` at `TOP_ADDRESS = 0xffff`
  (in bank 3 on `bc128`, so changing slot 3 can hide it). A stack access
  outside memory stops the CPU like `KIL` (stderr line, exit 0); floppy DMA wraps with `& 0xffff`.
