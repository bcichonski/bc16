# BC64 emulator

The BC64 is a made-up 8-bit computer that exists only as a Python emulator. It has the
**bc8186** CPU by default, 64 KB of address space and 16 I/O ports. The emulator is in
`src/bc64.py` (the console front end) and `src/bc64/`, where the machine is in `bc64_machine.py`:

| File | Contents |
|---|---|
| `bc64.py` | console front end: options, `main`, dumps the CPU view on halt (`bc64.dmp`) |
| `bc64/bc64_machine.py` | the machine: builds it (bus, devices, CPU), loads the ROM image, runs the CPU; importable as `from bc64.bc64_machine import Bc64, import_rom` |
| `bc64/bc818x_cpu.py` | the CPU: registers, flags, instruction decoder, ALU, call stack, debug trace |
| `bc818x_isa.py` (in `src/`) | the bc818x instruction set as plain data: the single source of the encoding, shared with the assembler (G14) |
| `bc64/bc64_mem.py` | `MemBus`, flat RAM, and `BankedMemBus`, the 64 KB window onto banked RAM |
| `bc64/bc64_io.py` | `IOBus` and the devices: keyboard, printer, tape recorder, clock, random generator, floppy drive, memory bus chip |
| `bc64/bc64_env.py` | host abstraction: console I/O (raw `getch`), files, debug log |
| `bc64/bc818x_disasm.py` | decodes one instruction at an address to text, from the ISA table (`decode`); used by `WebMachine.inspect_cpu` for the CPU window, no listing and no labels |
| `bc64/bc64_web.py` | browser-side machine (stdlib only): runs in slices, stops in `wait` on the keyboard, key map, prompt detection, media changes at a prompt ([E19](specs/memory/design-decisions.md)) |

Older generations are frozen as GitHub Releases, tagged `bc16-v1.0` (bc8181/8182 CPU, 16 KB, tape only) and
`bc32-v1.0` (bc8182 CPU, 32 KB, adds clock, random generator and floppy drive). See "Releases" in the README.

## Running it

From `src/`:

```bash
bc64 bc81asmc/bcOS/bcos_v1_3_0.b81                 # after `pip install -e .` (repo root), works from any directory
python bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81        # normal run (this is what ./run does)
python bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 d      # any 2nd argument turns on CPU trace
```

- The first argument is a **raw binary ROM image**. It is loaded at address `0x0000`, and
  execution starts there. A `.b81` image is made from an assembler `.btap` file with
  `./ftool btap2bin <in.btap> <out.b81>`.
- With trace on, the CPU appends the registers after every instruction to `cpudebug.log` in
  the current directory. This file grows very large very fast.
- When the CPU halts (`KIL`, a stack access outside memory, a memory access refused by the bus (see Memory), an unknown `EXT`
  sub-opcode or an unknown 16-bit ALU code, or a form the machine's CPU lacks, see The CPUs), the CPU's current view of memory is
  written to `bc64.dmp`, 65,536 bytes.
- On a terminal, keyboard input reads one character at a time with no echo (`msvcrt.getch` on
  Windows, `termios` raw mode elsewhere). In headless mode the keys come from the input instead
  (see below). Printer output goes to stdout, or to `--output` when given.
- The repo's shell scripts call `winpty python …`, because they were written for Git Bash on
  Windows. On Linux or macOS, call `python` directly.
- To run the machine in a browser instead, see [How to build and run the web console](#how-to-build-and-run-the-web-console).

### Options

| Option | Meaning |
|---|---|
| `--disk-a FILE` | disk image answered to the `Disk A name:` prompt |
| `--disk-b FILE` | disk image answered to the `Disk B name:` prompt |
| `--floppy-geometry TRACKSxSECTORS` | Set both drives. Default `128x16`. Use decimal tracks 1–255, a lowercase `x` and 16, 32, 64 or 128 sectors per track. Invalid values exit with status 2. |
| `--no-floppy` | do not attach a floppy drive: port `0x08` reads `0x00` and writes are ignored, so bcOS skips the floppy boot. Cannot be combined with `--disk-a`, `--disk-b` or `--floppy-geometry` (exit 2) |
| `--tape-dir DIR` | directory where `*.btap` tape files are read and written |
| `--input FILE` | file with the keystrokes to type; `-` reads stdin (the default when stdin is piped) |
| `--output FILE` | file that receives a copy of every printer byte |
| `--max-instructions N` | stop with exit code 3 after `N` instructions (at least 1) without a halt |
| `--random-seed N` | seed the port `0x5` random generator with `N` (decimal or `0x` hex, at least 0; a bad value is exit 2), so a run is reproducible. Without it the generator is seeded from the system |
| `--stack-marks FILE` | write one JSON object with [stack marks](#bdos-size-and-stack-depths) when the session ends, including on end of input, instruction limit or exception. The bdos figures use the bc128 layout |
| `--machine NAME` | the machine profile, `bc128` (the default), `bc64` or `bc64+`; see [Machine profiles](#machine-profiles). An unknown name is a usage error (exit 2) |
| `--protect-rom[=warn\|stop]` | optional ROM write protection (off by default, see [Memory](#memory)): `warn` (the default when no mode is given) prints the address, PC and value on stderr and lets the write proceed; `stop` halts the CPU cleanly without writing. An unknown mode is a usage error (exit 2) |
| `-h`, `--help` | list the options |

All options are optional and can be combined.

### Machine profiles

`--machine` picks a machine profile: a name, CPU and fitted bank count. The profiles are the `MACHINES` table in
`src/bc64/bc64_machine.py`, and the choices of the option come from that table.

| Profile | CPU | Memory and devices |
|---|---|---|
| `bc64` | bc8183 | 64 KB flat RAM, keyboard, printer, tape, clock, random generator and floppy port |
| `bc64+` | bc8186 | the same as `bc64` |
| `bc128` (default) | bc8186 | 128 KB in eight banks, the same peripherals plus the [memory bus chip](#memory-bus-chip) |

The CLI, `./run`, web console, e2e suite and measurements default to `bc128`.
All built discs need its [banked layout](05-bdos.md#bc128-layout). On `bc64` and `bc64+`
the installer reaches empty bank ports and the emulator ends with `KeyError`.

All profiles run the ROM and boot loader. Use the released discs and tools for legacy software.
`bc64-v1.0` runs on all three profiles. `bc64-v2.0` runs on `bc64+` and `bc128` at the reset
mapping. On `bc64` it stops at the first bc8186 instruction in `BDOS.SYS`.

`bc64` and `bc64+` differ only in the CPU. The bc8186 has the registers and frame instructions of experiment A
(#215, [The bc8186 additions](#the-bc8186-additions-215)) and [block copy and fill](#block-copy-and-fill-302). A
program that runs on `bc64` runs on `bc64+` with byte-identical output and memory. `--machine` alone does not select
headless mode, so `python3 bc64.py ROM --machine bc64+` on a terminal is the console. What each
CPU runs, and what a bc64 machine does when it meets a bc8186 form, is in [Feature sets and the guard](#feature-sets-and-the-guard).

### Console and headless mode

- **Console** (the default when stdin is a terminal and none of the headless options below is given): the keyboard is
  read with raw `getch`, and the disk and tape names are asked on the console. `--machine`, `--random-seed`,
  `--stack-marks`, `--protect-rom` and the trace word do not change this.
- **Headless** (any of `--disk-a`, `--disk-b`, `--no-floppy`, `--tape-dir`, `--input`, `--output` or
  `--max-instructions` is given, or stdin is not a terminal): keys come from
  `--input FILE`, or from stdin when it is piped or redirected (`< keys.txt`). Printer output
  goes to stdout, and also to `--output` when given.

### Monitor without a disc

- `--no-floppy` starts bcOS with no floppy drive. Port `0x08` reads `0x00` (no READY bit) and
  ignores writes, so bcOS skips the floppy boot and goes straight to its `> ` monitor prompt. Use it
  to test the monitor. It is a headless option. It cannot be combined with `--disk-a`, `--disk-b` or `--floppy-geometry`:
  that is a usage error, exit 2.

### Keys and Enter

- Every line ending in the key input (`LF`, `CR LF` or `CR`) is sent as one **CR** (`0x0d`),
  which is what Enter sends. Other bytes are sent as they are. Keys arrive one at a time, not
  line by line.
- A script is therefore an ordinary text file with one command per line.

### Prompts in headless mode

- `--disk-a` and `--disk-b` answer the `Disk A name:` / `Disk B name:` prompt every time the
  drive asks, so the answer still works after `EJECT`. As in the console, `.bdd` is added when
  the name does not end with it.
- Any other prompt, and a disk prompt for a drive with no option, takes the next line of the
  input. So `printf 'os.bdd\nls\n' | python3 bc64.py ROM` mounts `os.bdd` and then types `ls`.
- The devices ask for a name only when `Environment.media_prompts` is `True`, the default and
  the command line's setting. A host program that sets it to `False` never gets a prompt. It
  puts the media in with `insert` and takes them out with `eject`: on `FloppyDriveV1` for the
  disks (see Port 0x8) and on `TapeRecorder` for the cassette (see Port 0x2). See [E18](specs/memory/design-decisions.md).

### End of input

- When the emulator needs a key or a prompt answer after the last line of the input, it stops
  cleanly: exit code 0, output file closed, no memory dump. A program that is still waiting for
  keys stops at that point.
- A session that ends with `exit` halts the CPU, so it still writes `bc64.dmp`.

### Tape files

- With `--tape-dir DIR`, every relative `.btap` name is opened inside `DIR`. The recorder adds
  `.btap` to the name typed at the prompt, so `test` means `DIR/test.btap`. Absolute names are
  used as they are, and disk images are not affected. Without the option, tape files are in
  the current directory.
- A host program with `media_prompts` set to `False` gives the cassette path to
  `TapeRecorder.insert(path)`. The path is used as it is: no `.btap` is added. `eject()` takes
  the cassette out.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | the CPU halted (`KIL`, a stack access outside memory, a memory access refused by the bus (an address outside memory, a non-byte value, or a protected ROM write with `--protect-rom=stop`), an unknown `EXT` sub-opcode, an unknown 16-bit ALU code, a missing implied pair on the bc8186, a form the machine's CPU lacks, a bc8186 register or pair on a bc8183, or a bc8186 frame or block instruction with a bad operand byte; memory is dumped to `bc64.dmp`), or the input ended (no dump) |
| 1 | an exception in the emulator (the CPU prints the address and stack, Python the traceback) |
| 2 | usage error (argparse message, e.g. `--max-instructions 0` or an unknown `--machine` name) |
| 3 | `--max-instructions` reached without a halt (message on stderr, no dump) |

### Example session

From `src/`:

```bash
printf 'ls\nhellowrd\nexit\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --disk-a os.bdd --output out.txt
```

This boots bcOS from the ROM, mounts `os.bdd` as drive A, runs `ls` and `hellowrd`, and exits. The ROM,
`os.bdd` and `utils.bdd` come from the build (`cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`); they are not committed.

The default two-disc session mounts `utils.bdd` as drive B too. From `src/`, on copies of the discs:

```bash
printf 'b:\ntexted\nq\nexit\n' | python3 bc64.py bc81asmc/bcOS/bcos_v1_3_0.b81 --disk-a os.bdd --disk-b utils.bdd --output out.txt
```

This boots from `os.bdd` in A, makes B the active drive with `b:`, runs TextEd from `utils.bdd`, quits it with `q`
and stops the system. `--disk-b` answers the `Disk B name:` prompt the same way `--disk-a` answers the A prompt.
`out.txt` then holds the printer output, including the typed commands:

```
bcOS 1.3
booting from FDDlding
bDOS 1.5 shell
B800 bytes free
reading disc...
A>b:
B>texted
..............
TextEd v1.2
type h for help
texted>q
Bye!
B>exit
bye!
```

The disc is opened read-write, so a session can change it. This example leaves `os.bdd`
unchanged, but a program may not. Use a copy of `os.bdd` for tests. `out.txt` and `bc64.dmp`
are written to the working directory too.

## End-to-end tests

The e2e tests boot the whole system on the headless emulator, type a script, and compare the
printer output with a golden file. They are the `test_e2e_*.py` modules in `src/tests/`:

| Module | What it covers |
| :--- | :--- |
| `test_e2e_bcos.py` | bcOS monitor, with `--no-floppy` |
| `test_e2e_bdos.py` | bdos shell (`ls`, `cat`, `hellowrd`, `rm`, error messages, `cp`, checked on the same drive and to drive B) on a temp copy of the built `os.bdd` |
| `test_e2e_disc.py` | `os.bdd`: its catalog and positions against `disc.bddmanifest`, and a session on it |
| `test_e2e_texted.py`, `test_e2e_texted_commands.py`, `test_e2e_texted_flows.py` | TextEd on the default A/B setup: `os.bdd` in A, a temp copy of `utils.bdd` in B, `b:` then `texted`. Save and load happen on B |
| `test_e2e_utils_disc.py` | `utils.bdd`: its structure against `utils.bddmanifest`, its `BOOTSECT.BIN` and `BDOS.SYS` bytes equal to `os.bdd`'s, a reproducible build, and a solo boot in A |
| `test_e2e_calc.py` | calc, a bdos program on `utils.bdd`, on the default A/B setup: `b:` then `calc`. Its operations, the error messages, the wrapping arithmetic, `q` back to `B>`, and bdos still working from A afterwards |
| `test_e2e_theodore.py` | theodore on `utils.bdd`, on the default A/B setup: `b:` then `theodore`. The game and quit paths, and `theodore` not found when only `os.bdd` is booted |
| `test_e2e_toolchain.py` | a B program compiled, assembled, put on a disc and run |
| `test_e2e_harness.py` | self-tests of the harness |
| `test_e2e_machine_profiles.py` | monitor and released `bc64-v2.0` disc on all three profiles, including the clean stop on `bc64` and a comparison of `bc64+` with `bc128` (printer bytes, dump and boot instruction count) |
| `test_e2e_bc8186_exec.py` | compiled B on the normal build, including recursion, nested calls and bdio boundaries |
| `test_e2e_layout_shift.py` | the bdos scenarios and the smoke session on a disc with a grown `HELLOWRD.PRG`; proves layout changes need no golden edit |
| `test_cpu_run_to.py`, `test_web_run_to.py`, `test_web_inspect.py`, `test_disasm.py` (in `src/bc64/tests/`) | the run with a stop address in the CPU and in `WebMachine.step`, `inspect_cpu`, and the one-instruction decoder (the decoder also against the assembler, in `src/bc81asmc/tests/bc81asmc_disasm_tests.py`) |
| `test_e2e_web.py` | the web machine ([`bc64_web.py`](#web-machine-bc64_webpy)) on the built system: sliced equals scripted runs, prompt states, a disc hot swap without reset, and the rewind guard |

The harness is `src/tests/e2e_harness.py`. For each scenario it:

- reads the script `<scenario>.in.txt` and the golden `<scenario>.golden.txt` from `src/bc64/testdata/e2e/`;
- copies the disc to a temp dir and runs `bc64.py` with `--input`, `--output` and `--max-instructions`;
- fails on exit 3 (instruction limit), on any other non-zero exit, when the source disc changed, or
  when `cpudebug.log` appeared;
- checks that the marker strings appear in the output, so an empty output cannot pass;
- compares the output with the golden byte for byte.

Nothing is written into `src/`, and the built `src/os.bdd` is never changed (each test boots a temp copy).

### Running them

```bash
python3 run_tests.py < /dev/null              # from the repo root: all suites; builds first, then e2e
python3 run_tests.py --group e2e --machine bc128 < /dev/null  # explicit default profile
python3 run_tests.py --group e2e --no-build < /dev/null   # e2e only, no build (outputs must exist)
python3 run_tests.py --group e2e --tier happy < /dev/null # only the happy-path tests (main flows; what a pull request runs)
python3 run_tests.py --group e2e --changed origin/master < /dev/null # only the e2e areas affected since origin/master (none: nothing runs)
python3 run_tests.py --group e2e --area bdos < /dev/null  # only the modules of one area (repeatable): emulator, assembler, compiler, bcos, bdos, bcc64
python3 run_tests.py --group e2e --jobs 4 < /dev/null     # modules in parallel (default: CPU count; --jobs 1 = one process)
cd src && python3 -m unittest tests.test_e2e_bdos   # one module
```

The area of each module, the happy-path list and the rules that decide which areas CI runs for a change are in
`src/tests/e2e_areas.py`; the test pyramid and the tiers are described in `README.md`, "Testing".

`--machine NAME` sets `BC64_E2E_MACHINE` for e2e launches. The default `bc128` owns the goldens.
PRs compare profiles in the happy tier. Nightly and manual CI run every area on bc128.
On another profile `--update-golden` exits 2 and the writers also refuse updates.

The wall time of one emulator session is limited by its instruction budget (`max_instructions`, the test limit); the harness derives the wall ceiling
from the budget at a low floor rate, never below the call's own `timeout`, so a wall stop means a hung host process, and the error names the limit that
stopped the run. Slow modules are the `SLOW` list of `src/tests/e2e_areas.py` (README, "Testing").

### Regenerating goldens

After an intended change in output, regenerate all e2e goldens and the smoke transcript from the repo root:

```bash
python3 run_tests.py --update-golden < /dev/null
```

It builds first (add `--no-build` to skip the build) and runs the e2e suite with `BC64_UPDATE_GOLDEN=1`,
so the variable is set for the e2e suite only. To regenerate one module, run it from `src/` with the variable set:

```bash
BC64_UPDATE_GOLDEN=1 python3 -m unittest tests.test_e2e_bdos
```

With `BC64_UPDATE_GOLDEN=1` the test writes the golden and passes, so read the result before
committing: `git diff` for a changed golden, or the file itself for a new one. A run with no change
writes the same bytes. Then run `python3 run_tests.py` again; it should be green.

### Masks and derived positions

A system disc's file positions (track, sector, length) change when a program changes size, so the e2e
tests do not pin them:

- `test_e2e_disc` is the only test that checks the exact track, sector and length of system-disc files,
  against `plan_disc(src/disc.bddmanifest)`.
- Every other check that needs a position or an `ls` line gets it from `plan_disc()` through the harness
  (`planned_entry`, `ls_line` in `src/tests/e2e_harness.py`). `test_e2e_bdos` (`CATALOG_LINES`),
  `test_e2e_theodore` and the harness self-tests work this way.
- `DISC_MASKS` (in `e2e_harness.py`) is applied to both sides of each comparison for bdos sessions that load
  system-disc programs: `test_e2e_bdos`, `test_e2e_disc` (`disc_ls_all`, `disc_help`), `test_e2e_texted`
  (`texted_roundtrip`) and the smoke transcript in `test_bc64_smoke`. It masks:
  - the `SIZE TT SS LL` columns of an `ls` entry line, which become the placeholder `SIZE TT SS LL`;
  - the hex sector count in `; HHHH sectors free...`, which becomes `XXXX` (the entry count stays);
  - a progress line made only of dots, which becomes `<dots>`.

Names, attributes, the order of the lines and the presence of every line are never masked, so a missing
or renamed file still fails. Goldens and `smoke_transcript.txt` are stored masked, so they never contain a
position. Marker assertions run on the raw output, so they still check real positions. The bcos, toolchain
and bdio-buffered goldens are not masked: their output does not come from a system disc.

`test_e2e_layout_shift.py` checks the claim. It builds a disc whose `HELLOWRD.PRG` is grown by 8 sectors,
which moves every later program and changes the dots of `HELLOWRD`. It then asserts that the plan really
moved, runs the `ls`, `disc_ls_all`, `hellowrd` and smoke scenarios on that disc, and compares them with the
committed goldens and transcript under `DISC_MASKS`. It also checks that the `ls` lines from the shifted plan
appear in the output. The test only compares: it never writes a golden, even with `BC64_UPDATE_GOLDEN=1`.
So a program that changes size needs no test or golden edit.

### Discs

- Monitor scenarios use `--no-floppy` and no disc.
- `test_e2e_bdos128.py` uses `src/os.bdd`. `test_e2e_layout_refusal.py` also uses the frozen `bc64-v2.0` disc.
- Shell scenarios boot a temp copy of the freshly built `src/os.bdd`. `os.bdd` is not committed, so
  build it first (`python3 run_tests.py` does, unless `--no-build`). A change in bdos or a program shows
  in the goldens.
- TextEd scenarios boot a temp copy of `src/os.bdd` in A and a temp copy of `src/utils.bdd` in B. They
  run `b:` and then `texted`, so TextEd and its files are on B. The calc and theodore scenarios do the same, with `calc` or `theodore` in place of `texted`.
- The toolchain scenario also boots a temp copy of `src/os.bdd`. It compares only the program
  output, the section between `A>e2eprog` and the next `A>` prompt.
- Tests that boot the real ROM without a disc are in `test_e2e_rom.py`.

### Adding a scenario

1. Write the script `src/bc64/testdata/e2e/<name>.in.txt`: one command per line. A bdos script ends
   with `exit`; the monitor stops cleanly at the end of its input. `q` ends the session with
   `fatal error F0 at FF0C` and a bcOS `KIL` (exit 0). A bad-argument command such as `d 00` ends
   it with an empty-stack `RET` stop (exit 0, a line on stderr). Scripts may use either one only as
   the last command.
2. Add a test method to the module for that area. Call `check_golden` with the marker strings the
   output must contain, e.g. `A>ls` or `Hello world!`.
3. Generate the golden with `BC64_UPDATE_GOLDEN=1 python3 -m unittest tests.<module>`, then read it.
4. Assign the module an area in `src/tests/e2e_areas.py` (`MODULE_AREA`; a unit test fails for an unmapped module). Add a happy-path id to
   `HAPPY` only if the scenario is a main flow, not an edge case.
5. Run the module again without the variable, then `python3 run_tests.py < /dev/null`.

### Known failures

There are no known failures now. Known bugs are marked as `expectedFailure` tests that name
their issue, so they show as expected failures, not failures.

When a fix lands, the test reports an unexpected success: remove its decorator then.

## BDOS size and stack depths

On **bc64+**, the deepest session used **154 B** of CPU stack while BCC2 compiled `cp`.
The bdos variable stack reached **90 B**. Each depth is the **maximum reached, not a worst case**.
Recursion depends on the input. In particular, BCC2's stack use varies with the nesting of the source it compiles.

### Reproducing the measurements

Run `python3 scripts/measurements/stack_depths.py` from the repo root after a build.
The default (`--tier quick`) runs the e2e quick tier plus every slow module with `_corpus_` in its
name in full, to include deeper compiler inputs. Use `--tier full` for the whole tier or `--jobs N`
to set the worker count. `--keep DIR` saves marks in a new or empty directory. `--from DIR` reads
saved marks against the current build. `--size-only` skips the sessions.

These tables come from the default run on **2026-12-29**, with `200a1d257f7d` as the base commit
for #304. **253 sessions** matched the built `bdos.prg`. The **12 left out** never started bdos
and had no bdos image.

The script sets `BC64_E2E_STACK_MARKS` to an existing directory. The harness adds `--stack-marks FILE`
to each `run_session` command with a unique file name starting with the scenario. Sessions outside
`run_session` produce no marks (`test_bc64_smoke`, `test_e2e_machine_profiles`, `test_e2e_rom`,
`test_e2e_rom_protect` and the in-process `test_e2e_web`). Other sessions cover their disc programs.

### Linked image

The script assigns each span in `bdos.map` from one global symbol to the next (or `__end`)
to the object defining the first symbol. The entry stub and cells before the first function
count towards the shell. Shared library code counts once under libraries. See the [current bc128 map](05-bdos.md#memory-after-installation).

| Component | Bytes | Objects (bytes) |
| --- | ---: | --- |
| shell | 1966 | BDOS.O (1950), BDOSA.O (16) |
| bdio | 9805 | BDIO.O (8923), BDIOA.O (311), BDIOH.O (571) |
| libraries | 1365 | RUNTIME.O (244), STD.O (30), STDA.O (104), STDIOA.O (258), STRINGS.O (621), STRINGSA.O (108) |
| BDOS.SYS | 13136 | |

### Stack marks

Current marks track the kernel at `0x0280` in bank 7 and programs at `0x4000`. The call through
slot `0x37` counts once. The repeated call from common code into bank 7 adds no second mark.

The emulator records absolute pointers. It tracks the lowest `sssi` and watches writes to `xsxi`,
which mirrors the ABI v2 variable-stack head. The first head gives the image end before the entry
stub changes the image. The script matches this end and the image CRC-32 against the built files.
The bc8183 lacks `xsxi`, so it supplies no heads or image identities.

| Observed maximum | Bytes | Scenario |
| --- | ---: | --- |
| bdos variable stack | 90 | alloc_gap_ls |
| bdos CPU, shell | 48 | bdos_fatal_escape |
| bdos CPU, in a call | 59 | bdos_fatal_escape |
| Session CPU, total | 154 | bcc2_corpus_cp |

- **bdos variable stack** is the highest bdos head minus the image end (`__end`). It excludes
  arguments stored past the head for routines without a frame.
- **Shell** is total CPU depth after bdos starts while no program runs, including bdio work the shell calls directly.
- **In a call** measures down from `sssi` just after `cal :os_metacall` to `0x0008` with `F = 0x37`.
- **Total** uses the stack top minus the lowest `sssi`, including shell frames and nested calls.
  The top is `0xf9ff` on bc128 and was `0xfffe` in the bc64+ measurements below.
- **Own** starts just after the program call, including bdos calls.
  **Own without bdos** uses the same entry level and excludes time inside those calls.

### CPU stack by program

Each run is one program invocation. All PRGs in the five disc manifests ran. Identical images
on several discs share a row. The “other programs” row groups runs without a matching image.
Each depth column has its own maximum. **Deepest scenario** names a run with the largest total.
For BCC2, `bcc2_corpus_cp` gave 154 B total and 142 B own, while `bcc2_corpus_texted` gave
123 B own without bdos.

| Program | Discs | Runs | Total B | Own B | Own B without bdos | Deepest scenario |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| BASM.PRG | basm | 77 | 90 | 78 | 59 | basm_disc_headers |
| BASM2.PRG | basm | 42 | 96 | 84 | 54 | basm_lib_5 |
| BCC.PRG | bcc | 48 | 100 | 88 | 58 | bcc_corpus_bdioh |
| BCC2.PRG | bcc | 35 | 154 | 142 | 123 | bcc2_corpus_cp |
| BCC3.PRG | bcc | 33 | 105 | 93 | 63 | bcc3_corpus_bdioh |
| BLINK.PRG | bcc | 16 | 83 | 71 | 47 | bcc3_link_texted |
| CALC.PRG | utils | 8 | 54 | 42 | 42 | calc_bad |
| CAT.PRG | os, bcc, basm | 22 | 81 | 69 | 44 | bdos_cmdtable |
| CHA.PRG | os | 9 | 81 | 69 | 38 | bdos_cmdtable |
| CP.PRG | os, bcc, basm | 34 | 81 | 69 | 38 | bdos_cmdtable |
| FORMAT.PRG | os | 16 | 84 | 72 | 39 | bdos_format_confirmed |
| HELLOWRD.PRG | os, utils | 10 | 47 | 35 | 35 | bc_obj_run |
| LS.PRG | os, bcc, basm | 63 | 81 | 69 | 41 | bdos_cmdtable |
| RM.PRG | os, bcc, basm | 24 | 81 | 69 | 38 | bdos_cmdtable |
| TEXTED.PRG | utils, bcc | 26 | 81 | 69 | 54 | basm_workflow_texted |
| THEODORE.PRG | utils | 5 | 56 | 44 | 33 | theodore_big |
| other programs |  | 38 | 87 | 75 | 65 | shared_modules_ac1_run |

## Memory

- Every profile has one 16-bit CPU address space: 65,536 bytes (`0x0000`–`0xffff`). Three
  constants in `bc64/bc64_machine.py` name it: the memory size `0x10000`, the top address `0xffff` and the
  stack top `0xfffe`. On halt, `bc64.dmp` contains those 65,536 bytes in CPU address order.
  A bank visible twice appears twice in the dump. Unmapped banks are omitted.
- `bc64` and `bc64+` have flat RAM. On `bc128` the [memory bus chip](#memory-bus-chip) maps any of eight
  16 KB banks into each of four slots. Slots 0–3 start at `0x0000`, `0x4000`, `0x8000` and `0xc000`.
  At reset they show banks 0–3 respectively. Banks 4–7 start zeroed and retain their contents when unmapped.
- Slots sharing a bank see each other's writes immediately at the same offset. For example, with bank 5
  in slots 1 and 2, a store at `0x4010` also changes the byte fetched at `0x8010`.
- `OUT` reads its operand before switching banks and fetches the next opcode with the new mapping.
  To switch the slot containing the next instruction, put the continuation at that address in the
  incoming bank or run the switch from another slot.
- By default there is no ROM write protection: the OS image is loaded into ordinary RAM at
  `0x0000`. Optional write protection (`--protect-rom[=warn|stop]`, #36) is implemented in
  `MemBus` (`src/bc64/bc64_mem.py`) as a debugging aid:
  - **`warn`** (also selected by bare `--protect-rom`): prints
    `MEM at XXXX: write of 0xVV to protected ROM at 0xAAAA` to stderr (and the debug trace when
    trace is on) and lets the write proceed.
  - **`stop`**: refuses the write with `MemoryAccessError`, leaves the protected byte unchanged,
    and stops the CPU cleanly (`MEM at XXXX: write of 0xVV to protected ROM at 0xAAAA, CPU
    stopped`, exit 0, `bc64.dmp`).
  - **Ranges**: derived from `<rom_stem>.map`, or `bcos.map` in the ROM's directory when present,
    covering `org` up to the first `var_*` label inside the image (falling back to `user_mem` when
    no `var_*` label is present, else `end`) while excluding the bcOS slots written legitimately at
    run time:
    - table slot `0x14` (`0x0034–0x0035`), which the installer sets to `com_fatal` and `com_eject` restores on `bcos` (D19).
    - table slot `0x37` (`0x007a–0x007b`), which the installer sets to `com_call` (D24).
    - the bcOS variables (`var_*` labels, `0x0d12–0x0d3c` in bcOS 1.3, up to `user_mem` at
      `0x0d3d`).
    When no `.map` file is found beside the ROM, the bcOS 1.3 default ranges apply:
    `0x0000–0x0033`, `0x0036–0x0079` and `0x007c–0x0d11` (leaving `0x0034–0x0035`, `0x007a–0x007b`,
    `0x0d12–0x0d3c` and `0x0d3d` onwards writable). If a discovered `.map` file is malformed, has
    invalid `org`/`end` bounds, or has a nonzero `org` (since `bc64` always loads ROM images at
    `0x0000`), the emulator reports the map path on stderr and exits with code 2.
  - On `bc128` protection follows the physical bytes loaded at reset. For bcOS, mapping bank 7 into
    slot 0 allows a write at `0x0100`. Mapping bank 0 into slot 2 makes `0x8100` protected instead.
    The diagnostic gives the CPU address used for the write.
  - Start-up writes (loading the ROM via `import_rom` and installing `KIL` at `0xffff` via
    `write_top_kil`) bypass write protection; all CPU stores and floppy DMA writes are checked once
    running. As with other `MEM` stops (E20), `XXXX` is `PC` at the write (for `mov #pair, r`, `PC`
    has already advanced to the next instruction because of prefetch).
- At startup the CPU stack pointer `SS:SI` is `0xfffe`, and the emulator writes `0xff` (`KIL`)
  at `0xffff` after the ROM load. On `bc128` this is the last byte of bank 3. Mapping another bank
  into slot 3 exposes that bank's last byte at `0xffff`. The stack also uses the current mapping.
- The CPU stack grows downwards from `0xfffe` at reset. The installer moves it to `0xf9ff`. A stack instruction (`PSH`, `POP`, `CAL`, `RET`)
  that would read past the top of memory (an empty stack) or write below `0x0000` (overflow)
  stops the CPU cleanly, like `KIL`: nothing is changed, the PC stays on the instruction, and one
  line goes to stderr. The exit code is 0 and `bc64.dmp` is written. A `RET` whose top frame is a
  single push frame or an unknown tag stops the same way (see Stack frames).
- One device (the floppy drive) writes to and reads from memory directly (DMA). Its addresses wrap
  at `0xffff`, so a transfer past the top continues at `0x0000`. Reads and writes use the mapping in
  effect when the sector number is sent. A sector spanning a slot boundary uses both slots' banks.
- The bus (`MemBus`, `src/bc64/bc64_mem.py`) never wraps or masks. A read or write at an address outside
  `0 … size-1` (a negative address included), or a write of a value outside `0x00–0xff`, raises `MemoryAccessError`
  (attributes `kind`, `addr`, `value`), and the address is reported when both are bad. The CPU's own wraps (PC,
  register pairs, frame and block forms, the DMA above) are unchanged.
- A refused access inside an instruction is a memory stop (#63, [E20](specs/memory/design-decisions.md)): one line on
  stderr, `MEM at XXXX: <message>, CPU stopped`, where `XXXX` is the PC at the fault (not rewound). The exit code is 0
  and `bc64.dmp` is written. Partial effects of that instruction are not undone: on the 64 KB machine `psh pc` with
  PC above `0xff` writes its push tag and stops with PC on the `PSH`; `mov #pair, pc` with PC above `0xff` stops with
  PC on the next instruction and memory unchanged.

## The CPUs (bc8183 and bc8186)

There are no interrupts. Instructions are 1–5 bytes long. The high nibble of the first byte
is the opcode. The full instruction set and its encoding are in
[02-assembler.md](02-assembler.md).

The numbers of the encoding (registers, condition codes, opcodes, sub-opcodes, ALU operations, stack tags,
the `KIL` byte) and a table of every instruction form are written once, in `src/bc818x_isa.py`. The CPU
imports them and does not write an opcode value itself; the assembler uses the same module (G14). A
disassembler that decodes with the form table is planned in #178.

An unknown `EXT` sub-opcode (`JRX` uses 0x1 and 0x2) stops the CPU like a stack fault: one line
on stderr (`EXT at XXXX: unknown sub-opcode 0xN, CPU stopped`), nothing is changed and the PC stays
on the instruction.

An unknown 16-bit ALU code (a `5F` byte whose group or op is not in the CPU's table) stops the CPU in the same
way on every profile: one line on stderr and in the trace (`CLC at XXXX: unknown 16-bit ALU code 5F NN, CPU
stopped`), the PC stays on the instruction, then the machine halts with exit 0 and `bc64.dmp`. It no longer raises.

### Nominal clock and speed

The emulator counts instructions, not clock cycles, so the CPUs have no real clock. The clock below is **nominal and
speculative**: the measured speed times an assumed 10 clocks per instruction, about what a Z80 needs.

| CPU | Emulator | MIPS, native | MIPS, Chrome | Nominal clock |
| :--- | :--- | ---: | ---: | ---: |
| bc8181, bc8182 | the older generations | not measured | not measured | 3–4 MHz (taken from the bc8183) |
| bc8183 | before #303 (the #299 baseline) | 0.29–0.40 | not measured there | 3–4 MHz |
| bc8186 | since #303 | 1.26–1.28 | 0.59–0.65 | 13 MHz (about 6 MHz in Chrome) |

MIPS is millions of guest instructions per wall second. The first figure of a native range is the `texted.b` compile,
the second the `BDOS.SYS` link; the Chrome range is the link, then the compile. The instruction counts, seconds and
dates are under [Performance](#performance).

- **Most of the step from 4 to 13 MHz is the emulator (#303), not the CPU.** A bc8183 program should run at a similar
  MIPS on today's emulator; that was not measured.
- **The bc8186 also needs fewer instructions for the same work:** the `BDOS.SYS` link takes 8.1 M instead of 42.0 M,
  partly through better compiled code and the block instructions, which count as one instruction per byte and
  need no loop code.

### Feature sets and the guard

Every form of `FORMS` in `src/bc818x_isa.py` carries the CPU that has it (`cpu`). The 67 bc8183 forms keep their
indexes; the frame forms of #215 and the block forms of #302 follow, both tagged `bc8186`.
`bc8186` is a superset of `bc8183`: a CPU of a given name runs the forms tagged with its own name and the names
below it.

The CPU of a profile is built with the forms it lacks computed once. When it lacks none (the bc8186 CPU, which has every form),
decode is unchanged and costs nothing extra. When it lacks some (the bc8183 CPU lacks the frame and block forms), an instruction whose first byte can start one of
them is checked before it runs. On a match the CPU does not execute it: one line on stderr and in the trace,
`<syntax> at XXXX is a bc8186 instruction; bc8183 CPU stopped`, then the machine halts with exit 0 and `bc64.dmp`,
as with the unknown `EXT` sub-opcode. The `bc64` profile runs the bc8183 CPU, so this is how a bc8186 form stops there.

A bc8183 also stops on a bc8186 register or pair: `<MNEMONIC> at XXXX names the bc8186 pair esei; bc8183 CPU
stopped`, with the PC on the instruction and nothing else changed. A pair field stops it on either number of the
pair, as either one selects the pair on a bc8186: `6` or `2` (`esei`), `7` or `3` (`xsxi`). This holds for every
instruction that reads a pair field: `mov` to or from memory, `cal r` (`A0 20` stops before it pushes its frame),
`jmp t, r`, `jrx t, r` (taken or not) and the 16-bit ALU forms. A zero divisor does not hide the pair
(`div esei, 0x0000` stops). One exception: a `jmp t, r` that is not taken and holds `2` or `3` falls through, as
before #215, because a bc8183 program may hold any nibble in the field of a jump it never takes.

On a bc8186 the alias numbers `2` and `3` are aliases of `esei` and `xsxi` in the pair fields of the forms that
existed before the frame instructions: memory `mov`, `cal r`, `jmp t, r`, `jrx t, r`, and the 16-bit ALU forms with
one pair or an immediate. There they work like `6` and `7`. The frame sub-opcodes `E3` to `E6` take only `6` and `7`
(their pair tables hold segment numbers only): `E6 06` selects `esei`, but `E6 02` stops with the frame operand
message (`EXT at XXXX: frame sub-opcode 0x6 does not accept the operand byte 02, CPU stopped`).

The assembler checks the same tags, see [02-assembler.md](02-assembler.md#usage).

### The bc8186 additions (#215)

CPU version 1.6 (20261228). Since #301, compiled B programs including `BDOS.SYS` use the frame pointer
and frame instructions from [experiment A](analysis/01-machine.md#frame-instructions).
BASM accepts all frame forms (#318). The compilers use short `E3` loads and stores, short `E5`
constant stores and `mov xsxi, pp` (`E6`). B has no `&x`, so `E4` is assembly only (#341).
The ROM and boot loader stay bc8183 code.

- **Registers** (M13): `ei` = `2`, `xi` = `3`, `es` = `6`, `xs` = `7`. Pairs, encoded by the segment register's
  number: `esei` = `6` (general purpose) and `xsxi` = `7` (the frame pointer). Number `0` stays reserved, `A` and
  `E` are free. The registers work wherever the same bc8183 field takes a register (`mov`, `psh`, `pop`, the 8-bit
  ALU, memory pairs, `cal`, `jmp`, `jrx`, the immediate and one-pair 16-bit forms). The assembler rejects the new
  registers where it rejects the bc8183 ones: `in` and `out` registers, `jmr t, r`, `clr pair` and the
  register-register 16-bit form. For `in`, `out`, `jmr` and `clr` that is a rule of the assembler only: the bc8186 CPU
  does not check the operand and executes hand-encoded bytes of these forms (`D8 12`, `out #a, ei`) with the
  register number as given. The register-register 16-bit form is not one of them, see below.
**Frame instructions**, sub-opcodes of `EXT` (`E`):

| Sub-opcode | Does |
|---|---|
| `E3 rm [o]` | `mov` a byte register or a word pair between a register and `#[xsxi+o]` (load or store) |
| `E4 pk [o]` | `mov pp, [xsxi+o]`: `pp` = the address `xsxi + o`, no memory access |
| `E5 wk [o] imm` | `mov #[xsxi+o], 0xHH` or `0xHHHH`: a constant store |
| `E6 dp` | `mov xsxi, pp` (`d` = 0) and `mov pp, xsxi` (`d` = 1) |

The offset `o` has four kinds: a short constant (one byte, sign-magnitude, -127..+127), a long constant (two bytes,
sign-magnitude, -32767..+32767), an 8-bit register (zero-extended) and a pair (added modulo 64 K). The address wraps
at 64 K. A word moves big-endian (G6). The encodings are in [02-assembler.md](02-assembler.md#the-bc8186-frame-forms).

- **Bad operand.** A frame instruction whose register, pair or kind nibble the CPU does not accept stops it cleanly:
  `EXT at XXXX: frame sub-opcode 0xN does not accept the operand byte NN, CPU stopped`, the PC on the instruction,
  exit 0 and `bc64.dmp`.
- **A bc8183** stops on `E3`-`E6` with the message above (`<syntax> at XXXX is a bc8186 instruction; bc8183 CPU
  stopped`) and on a bc8186 register or pair. The frame instructions run off the `jrx` path, so a bc8183 program is
  not slower.

### Block copy and fill (#302)

On the bc8186, `esei` holds the number of bytes left. Each execution with a nonzero count transfers one byte
and reduces the count by one. Addresses wrap modulo 64 K. All flags and `a` stay unchanged.

| Instruction | Bytes | Transfer and pointer updates |
|---|---|---|
| `cpl esei` | `E8 60` | Copy from `csci` to `dsdi`, then increment both pointers. |
| `cpr esei` | `E9 60` | Copy the last remaining byte, at offset `esei - 1` from both bases. Keep `csci` and `dsdi` fixed. |
| `fil esei` | `EA 60` | Write `a` at `dsdi`, then increment `dsdi`. |

PC stays on the instruction while bytes remain. The CPU fetches it again each time, so overwriting the
instruction changes the next fetch. The last transfer advances PC by two. An initial count of zero takes
one execution and only advances PC. A positive count of *n* takes exactly *n* guest instructions.

An instruction limit or web slice can end between bytes. Another `Bc64.run` on the same machine or the
next `WebMachine.step` continues with the remaining count and pointers. The CLI exits with code 3 at
`--max-instructions`. The CPU updates the pairs only after a successful write, so a bus refusal stops
with the pairs still describing the failed byte and the work left.

The bc8186 accepts only operand byte `60`. For example, `E8 20` stops with
`EXT at XXXX: block sub-opcode 0x8 does not accept the operand byte 20, CPU stopped`.
On `bc64` the bc8183 stops before executing any of the three valid forms, for example
`cpl esei at XXXX is a bc8186 instruction; bc8183 CPU stopped`. Both stops leave PC on the
instruction and the CLI writes `bc64.dmp` and exits with code 0.

### 8-bit ALU encoding

The 8-bit ALU ops use the `CLC` opcode (`0x5_`). The low nibble `s` of the first byte selects the form:

- `s` = 0…6: immediate, `5s ii`, A = A op `ii`.
- `s` = 7, D, E: `not`, `inc`, `dec`, 1 byte.
- `s` = F: EXT, the 16-bit ops.
- `s` = 8 exactly: long register form `58 ro`. The register `r` is the high nibble of byte 2 and the operation `o` (0…6) its low nibble, so A = A op reg[r]. This is the only register form the assembler emits, and it covers every op, `shl` and `shr` included.
- `s` = 9…C: short register alias `5(o|8) r0` for `o` = 1…4 (sub, and, or, xor) only. The register is the high nibble of byte 2. The CPU accepts it, but the assembler never emits it, and no short form exists for `shl`, `shr` or `not`.

So `shl r` is `58 r5` and `shr r` is `58 r6`; see [E15](specs/memory/design-decisions.md).

### Registers

| No. | Name | Width | Purpose |
|---|---|---|---|
| `0x1` | `A` | 8 | accumulator; all 8-bit ALU ops work on it |
| `0xB` | `F` | 8 | flags |
| `0x8` / `0x4` | `CS` / `CI` | 8 + 8 | "C segment / C index"; together the `CS:CI` pair (`csci`) |
| `0x9` / `0x5` | `DS` / `DI` | 8 + 8 | "D segment / D index"; together the `DS:DI` pair (`dsdi`) |
| `0xD` / `0xC` | `SS` / `SI` | 8 + 8 | stack pointer `SS:SI`, grows downwards |
| `0xF` | `PC` | 16 | program counter |

Memory can only be reached through a register pair, which forms the address
`hi << 8 | lo`: `CS:CI`, `DS:DI`, `SS:SI` (and `A:F` inside the CPU). The 16-bit ALU works
on the pairs `csci`, `dsdi` and `af`. The assembler rejects every 16-bit ALU op with destination `af`
(see [02-assembler.md](02-assembler.md), A8); the CPU itself still executes such a hand-encoded op.

The register-register form has an implied second pair. The CPU reads only the first pair and
uses `csci` → `dsdi`, `dsdi` → `csci` and `af` → `csci` as the second one. The assembler
accepts only the implied pair as the second operand (`add csci, dsdi`, `add dsdi, csci`).
Both CPUs ignore the second nibble, so the hand-encoded `5F A8 86` adds `dsdi` to `csci`.

On the bc8186 a first pair with no implied partner stops the CPU at the instruction (#315).
This includes `esei` (6 or 2) and `xsxi` (7 or 3). For example, `5F A8 68` reports
`CLC at XXXX: no implied second pair for esei, CPU stopped` on stderr and in the trace.
Registers, flags and memory stay unchanged. The CLI writes `bc64.dmp` and exits with code 0.
The immediate and unary forms still accept both pairs. A bc8183 keeps its existing stop
for a pair it lacks.

A 16-bit ALU op with destination `af` (`add`/`sub`/`mul`/`div`/`mod`/`and`/`or`/`xor af, 0xHHHH`, `shl`/`shr af, 0xHH`, and `op af, csci`) reads `A:F` as one 16-bit value, `F` being the low byte. It stores bits 15–8 of the result in `A` and drops the low byte: `F` gets the `Z/N/C/O` flags of that op. `af` is allowed, but it is not meant for 16-bit arithmetic; use `csci` or `dsdi` ([E14](specs/memory/design-decisions.md)).

### Flags (`F`)

| Bit | Flag | Set when |
|---|---|---|
| 0 | `Z` zero | stored result (`A` or the destination pair) == 0 (`Z` is 1 after reset) |
| 1 | `C` carry / borrow (unsigned) | `add`, `inc`, `mul`: unwrapped result > 0xff (> 0xffff for 16-bit ops). `sub`, `dec`: unwrapped result < 0 (a borrow). `and`, `or`, `xor`, `not` clear it |
| 2 | `N` negative | bit 7 (bit 15 for 16-bit ops) of the stored result |
| 3 | `O` signed overflow (two's complement) | `add`, `inc`: both operands have the same sign and the result's sign differs. `sub`, `dec`: the operands' signs differ and the result's sign differs from the first operand's. 16-bit `mul` sets it like `C`. `and`, `or`, `xor`, `not` clear it |

Examples (8-bit):

| Operation | Result | `O` | `C` |
|---|---|---|---|
| `0x7f + 1` | `0x80` | 1 | 0 |
| `0xff + 1` | `0x00` | 0 | 1 |
| `0x00 - 1` | `0xff` | 0 | 1 |
| `0x80 - 1` | `0x7f` | 1 | 0 |

`C` is the unsigned carry or borrow, so an unsigned comparison by subtraction is tested with `jmr c` / `jmp c`. `O` is the signed overflow: it tells whether the two's-complement result is out of range. This is decided in [E13](specs/memory/design-decisions.md) (#54).

The shift flags (8-bit `shl`/`shr` and 16-bit `shl16`/`shr16`) are decided in [E12](specs/memory/design-decisions.md).
`w` is the width (8 or 16), `n` the shift count and `v` the operand:

| Flag | `shl`, `shl16` | `shr`, `shr16` |
|---|---|---|
| `Z` | stored result == 0 | same |
| `N` | top bit of the stored result (bit 7, or bit 15) | same |
| `C` | last bit shifted out: bit `w - n` of `v` | last bit shifted out: bit `n - 1` of `v` |
| `O` | `1` if the stored result, read as signed, is not the signed operand × 2ⁿ (signed overflow, as `add x, x` for n = 1); for n ≥ w: `1` if `v` ≠ 0 | `0` (logical shift) |

`C` is 0 for a shift by 0 or by more than the width. A shift by 0 also clears `O`.

Example: `0x40 << 1` gives `O` = 1 (64 → 128 doesn't fit), `0xC0 << 1` gives `O` = 0 (−64 → −128 fits).

Bits 4–7 exist but the CPU doesn't use them. `MOV` into `A` also updates `Z` and `N`.
`OUT #r, r2` leaves `C` and `O` at 0 (the value it sends is 0..0xff). The immediate form `OUT #r, HH` (`Dr HH`) changes no flags.

16-bit `div` and `mod` by zero leave the destination pair unchanged and set `O`; `Z`, `N` and `C`
keep their values. Nothing is printed and execution goes on. A `div` or `mod` with a non-zero
divisor clears `C` and `O`. Programs test the result with `jrx o` or `jmp o`
right after. This is decided in [E10](specs/memory/design-decisions.md); that the destination
is left unchanged is still for the owner to confirm (#136). On `af` the same test leaves `A` unchanged and only sets `O` in `F`.

### Stack frames

The CPU stack is tagged. Each push stores a type byte next to the data:

| Operation | Bytes written (downwards from `SS:SI`) |
|---|---|
| `PSH r` | `0x10` (push frame), value: 2 bytes |
| `CAL` | `0xC0` (call frame), return-hi, return-lo: 3 bytes |

`RET` looks at the frame type on top of the stack:
- a call frame returns normally;
- if the top is **two push frames**, `RET` uses them as the return address: the high byte is
  the last pushed value, the low byte the one pushed before it (`psh lo; psh hi; ret` works as
  an indirect jump);
- if the top is a **single push frame** with no push frame directly below it (for example a push
  over a call frame), or the top tag is neither `0x10` nor `0xC0`, `RET` stops the CPU cleanly,
  like `KIL`: PC stays on the `RET`, nothing is changed, one line goes to stderr, exit code 0 and
  `bc64.dmp` is written.

The bounds check (the stack bytes must be inside memory) comes first and reports `empty stack`.

`POP` doesn't check the frame type. When the CPU throws an exception it prints the decoded
stack (`CAL addr` / `VAL value` lines).

## I/O devices

All devices sit on the I/O bus, addressed by port number with `IN`/`OUT`. The port number
always comes from a register (`out #ci, a`) or a 4-bit immediate on `IN`.

### Port 0x0: terminal keyboard

- `IN` blocks until a key is pressed and returns its ASCII code. There is no echo; bcOS
  echoes keys itself.
- `OUT` is ignored.
- In the web machine ([`bc64_web.py`](#web-machine-bc64_webpy)) an `IN` with no key queued stops the run in the `wait` status, with PC on the `IN`, and re-executes it when a key is typed ([E19](specs/memory/design-decisions.md)). Only the keyboard may defer host input: every other host interaction (floppy, tape, printer, clock, random) completes synchronously, and the machine raises if another port defers.

### Port 0x1: terminal printer

- `OUT` prints the byte as a character.
- `IN` always returns `0x40` (ready).

### Port 0x2: cassette tape recorder

The tape is a host file. In console mode (`media_prompts` `True`, the default) the recorder asks for
the name when a tape is opened: on the console, or from the next input line in headless mode. The
typed name gets `.btap` added, and the file is in the current directory, or in the `--tape-dir` folder
(see [Running it](#running-it)). In host mode (`media_prompts` `False`) there is no prompt: the inserted
path is used as given, with no suffix added. One tape bit is stored as one byte (`0x00`/`0x01`),
LSB first, so a `.btap` file is 8× the size of its data.

With `media_prompts` `False` the recorder never asks for a name. The host puts a cassette in
with `TapeRecorder.insert(path)` and takes it out with `eject()`; with no cassette, opening a
tape for read or write gives the tape error state. Whenever a tape file is open (armed for read
or write, moving, or back in ready with the file still open), `insert` and `eject` close it and
the recorder ends the tape as end of tape, status `0x88`, sticky until the ready command (see
[End of tape](#end-of-tape)). Only with no open file do `insert` and `eject` just change the
cassette.

Command byte written to the port. The `TX` bit `0x02` must be set; the first matching bit
wins:

| Bit | Meaning |
|---|---|
| `0x40` | open a tape for **write**: asks for the file name in console mode; in host mode it uses the inserted cassette, and with none it gives the tape error state |
| `0x80` | open a tape for **read**: asks for the file name in console mode; in host mode it uses the inserted cassette, and with none it gives the tape error state |
| `0x20` | start the motor (begin the read/write sequence) |
| `0x10` | stop and go back to ready. The file is closed only if the tape was moving (`0x20`) or is at end of tape; a tape armed for read or write and returned to ready without `0x20` keeps its file open, and `insert` / `eject` then close it and give `0x88` |
| `0x01` | data bit (when none of the above is set): written to the tape, or a read is triggered |

Status byte read from the port:

| Bit | Meaning |
|---|---|
| `0x80` | open for read |
| `0x40` | open for write |
| `0x20` | moving |
| `0x10` | ready |
| `0x08` | error (e.g. file not found, wrong state transition, end of tape) |
| `0x02` | TX: a bit is available |
| `0x01` | data bit |

While moving in read mode, every `IN` reads the next bit from the file. bcOS wraps all of
this in `tape_write8/16`, `tape_read8` and `tape_*_blk` (see [04-bcos.md](04-bcos.md)).

#### End of tape

A read past the end of the file is a status, not an error in the emulator. It is the same on
both read paths: the moving read (`0x80` and `0x20`, one bit per `IN`) and the bit handshake
(`0x01` with `TX`).

- The status is `0x88`: open for read and error.
- The motor stops (`0x20` is cleared), and no bit is available (`TX` and `DX` are cleared).
- The state is sticky. Later reads return the same status and do not read the file.
- Only the ready command (`0x12`) leaves it. The file is closed, the state goes back to ready
  (`0x10`), and the error is cleared.

bcOS does not crash. `tape_read8` sees that the motor has stopped, so the load fails. `l` prints
`load error bad preamble` (the tape ends inside the 24-byte header) or `load error bad data`
(the tape ends inside the data), and then sends `0x12`.

### Port 0x3: real-time clock

The clock uses the host's local time.

| Write | Effect |
|---|---|
| `0x01` | latch the time; the next 3 reads return hour, minute, second |
| `0x02` | latch the date; the next 3 reads return year−2000, month, day |
| `0xff` | reset to ready |

Reading in the ready state returns `0x80`. Reading in any other state returns `0xff` (error).

### Port 0x5: random number generator

- `IN` returns a random byte `0x00`–`0xff`. With `--random-seed N` the sequence is the same on every run;
  without it the sequence differs per run.
- `OUT` is ignored.

### Memory bus chip

Only `bc128` has these two readable ports (#305, E23). **Do not probe for the chip** on `bc64` or
`bc64+`. Both ports are empty there and an access ends the emulator with `KeyError`.

| Port | High nibble (bits 7–4) | Low nibble (bits 3–0) | Reset |
|---|---|---|---|
| `0x6` | bank in slot 0 | bank in slot 1 | `0x01` |
| `0x4` | bank in slot 2 | bank in slot 3 | `0x23` |

`OUT` sets both slots together. Only the low byte counts, even when the source is PC. A nibble
of `F` keeps that slot unchanged. Every other nibble wraps modulo the fitted bank count, so
`8`–`E` select banks 0–6 on `bc128`. `IN` returns the banks in effect, so saving both bytes
and writing them back restores the mapping. For example, from reset, writing `0xFD` to `0x6`
keeps bank 0 in slot 0, selects bank 5 in slot 1 and reads back as `0x05`. See [Memory](#memory)
for the effect on running code, the stack and DMA.

### Port 0x8: floppy disk drive (FDD v1)

There are two drives, **A** and **B**, for 3" disks. By default each disk has 128 tracks ×
16 sectors × 128 bytes = **256 KB** (2,048 sectors). Tracks 64 to 127 are the "second side" only in
the numbers: the emulator has no sides or heads, so the drive addresses all 128 tracks the same way.

`FloppyDriveV1` uses the selected geometry for range checks, blank images and byte offsets
(`(track × sectors per track + sector) × 128`). The commands still take two bytes, track then sector.
The [bdos build](05-bdos.md#disc-geometry), image and drives must agree. A mismatch is not detected.
Only `test_e2e_geometry` built and booted a system with `--floppy-geometry 80x32` in the emulator.
All shipped discs use the default.

Each disk is a host file. In console mode (`media_prompts` `True`, the default) the drive asks for the
name on the console the first time a drive is used, adds `.bdd` to the typed name, and creates an
empty (zeroed) disk file if it doesn't exist. In host mode (`media_prompts` `False`) there is no prompt:
the inserted path is used as given, with no suffix added. Sectors
are moved by **DMA**, straight between the disk file and emulator memory.

| Command (OUT) | Extra bytes | Effect | Status afterwards |
|---|---|---|---|
| `0xf0` ping | – | detect the drive | `0x11` (`READY \| FDDv1`) |
| `0xf1` configure | addr-hi, addr-lo | set the DMA address for sector transfers | `0x10` |
| `0xfa` / `0xfb` | – | make drive A / B active | `0x10` |
| `0xf2` read | track, sector | copy 128 bytes from the disk to memory at the DMA address | `0x10` or `0xe2` |
| `0xf3` write | track, sector | copy 128 bytes from memory at the DMA address to the disk | `0x10` or `0xe3` |
| `0xf4` eject | – | close the active drive's disk file and clear its name, in both modes. Console mode: the next access asks for a name again. Host mode (`media_prompts` `False`): no prompt, so the next access gives the empty-drive failure (`0xe2` / `0xe3`) until the host inserts a disc | – |

**Host API.** A host program puts the disks in with `FloppyDriveV1.insert(drive, path)`: `drive`
is `'A'` or `'B'`, and `path` is the disk file used as given. `None` makes the drive empty. Any
other drive letter raises `ValueError`. `eject(drive)` is `insert(drive, None)`. Adding `.bdd` to
a name and asking for the name the first time a drive is used are console behaviour, that is,
`media_prompts` `True` (the default). With `media_prompts` `False` the devices never ask (see
[E18](specs/memory/design-decisions.md)).

Bytes sent while a command waits for its extra bytes (the address, track and sector bytes) are
always data, whatever their value, even `0xf0` to `0xfb`; a track or sector out of range
gives `0xe2` for a read and `0xe3` for a write.

A write ends in `0x10`, or in `0xe3` when the track or sector is out of range, the host wrote
fewer than 128 bytes, or the host seek or write raised `OSError`. The emulator keeps running:
the failure is a status, never an exception. The status stays until the next command.

Status codes (read with `IN`): `0x10` ready, `0x01` FDD v1 version bit, `0xe1` drive
failure, `0xe2` read failure (also used for a track or sector out of range on a read), `0xe3` write
failure (also used for a track or sector out of range on a write, a short write, or a host
`OSError`). Software checks for errors with `status & 0xe0`.

### Web machine (`bc64_web.py`)

`bc64/bc64_web.py` is the browser-side machine: pure Python and stdlib only, so it also runs under
Pyodide. It runs the same machine as the console in slices, and it never blocks on the host. Only the keyboard may defer host input (the `IN` on port 0x0 stops in `wait`); every other host interaction (floppy, tape, printer, clock, random) completes synchronously ([E19](specs/memory/design-decisions.md)).

- `WebMachine(rom, readstr_loop, promptbuf, disk_a=, disk_b=, tape=, random_seed=, machine=, page0_readstr_loop=)` powers on with the
  discs and cassette given (each is a host path, or `None`); the two addresses come from `bcos.map`
  (`read_map_addresses(path)`). For bc128 shell prompts, pass `page0_readstr_loop` from `bdos7.map` too.
- `step(n)` runs at most `n` instructions (`n` < 1 is `ValueError`) and returns `(status, output)`.
  The statuses are `"running"` (the slice ended), `"wait"` (the program reads the keyboard with no key
  queued) and `"halted"` (a `KIL`, or an empty-stack `RET`; sticky). `drain()` returns the printer
  bytes buffered since the last call. The results do not depend on the slice size.
- `step(n, stop_at)` takes an optional stop address (an integer from `0x0000` to `0xffff`, else `ValueError`). The run
  ends **after** the instruction that brings PC to that address, so the instruction there has not run yet, and the status
  is the fourth value `"stopped"`. At least one instruction runs before the comparison, halt beats stop, and a wait is a
  wait, never a stop. A stop address uses its own run loop in the CPU (`run_slice(limit, stop_at)`); without it the fast
  loop runs unchanged. The machine keeps no target: the caller passes the address on every slice.
- `inspect_cpu()` is read-only and works in every state: it returns plain numbers, strings and lists with the CPU name, every
  register by name (PC included), the flags Z, C, N, O (the bits the conditions test, not the value of `F`) and the
  instruction at PC (address, bytes, text, decoded or not). The text follows the assembler's syntax; a byte that matches
  no form is `.db 0xHH`. The decoder is `bc64/bc818x_disasm.py`.
- `type_keys(data)` queues host keys for the keyboard port. Host keys map to machine bytes: CR, LF and
  CR LF (also split across two calls) give one `0x0d`; `0x7f` and `0x08` give `0x08`; Tab and printable
  ASCII are kept; arrow and function-key sequences (`ESC [ …`, `ESC O …`), OSC/DCS strings ending in
  `BEL` or `ESC \`, Alt+key, a lone ESC, other control bytes and bytes `≥ 0x80` are dropped.
- `at_prompt()` returns `"shell"`, `"monitor"` or `None`. It is not `None` only at the shell or monitor
  command prompt (the `readstr_loop` wait with the matching command buffer; see
  [E19](specs/memory/design-decisions.md)).
- `insert_disc(drive, path)` and `insert_tape(path)` change the media (`None` ejects) only at a prompt;
  otherwise `MediaNotAllowed`. Media come from the host (see [E18](specs/memory/design-decisions.md)).

The e2e test `src/tests/test_e2e_web.py` runs the machine on the real built system, compares sliced and
scripted runs, checks the prompt states and a disc hot swap, and checks the rewind guard.

The browser page of the web console is `src/web/` (`index.html`, `app.js`, `cpu.js`, `worker.js`, `style.css`, and `fonts/`, the IBM Plex Mono font with its OFL licence). `app.js` runs the page, the drive picker and the xterm terminal; the terminal is sized to 80 columns for every window width from 432 px up, and the print head and paper scroll are decorative and off under reduced motion. `worker.js` is a module worker: it hosts Pyodide, loads the site assets into it, keeps the disc groups and the user uploads, and drives `WebMachine` in slices, so the page never blocks on the machine. `scripts/make_web.py` copies the page into the site root beside `bc64py.zip`, `rom/`, `discs/`, `fonts/` and `manifest.json`, and writes each disc's group (System, Source or Work) into the manifest. The release-suite test `scripts/tests/test_web_site.py` checks that layout from stand-in build outputs, without a browser: local references resolve, and external URLs are https and version-pinned. The xterm script and stylesheet also carry integrity and crossorigin. The Pyodide runtime is loaded from a version-pinned https URL with no integrity metadata (no SRI). The page itself is checked by hand in Chrome.

The **CPU window** (#271, `src/web/cpu.js`) is a toolbar toggle that opens a panel beside the terminal (under it at 960 px or less). It shows the registers, the flags, and the address, bytes and text of the instruction at PC, and has *Step* (one instruction) and *Run to* (a hex address; the run stops there and pauses). Both work while the machine is paused or waiting. *Step* on a keyboard `IN` with no key queued executes nothing and says so: type a key and step again. An armed address stays armed while the machine waits for a key (so arm an address at `A>`, type `ls`, and the run stops in `ls`), and is cleared by *Pause*, *Reset*, *Cancel* and by closing the window. The window pulls state with the `snapshot` message (`view: "cpu"`) once when it opens and once per non-running state; with the window closed the page sends no `snapshot`, `step` or `run_to`, so the speed is unchanged.

## How to build and run the web console

The web console is the BC64 in a browser tab: the Python emulator runs under Pyodide in a module Web Worker, and the page
is a static site. Chrome is the only supported browser for now.

You need:

- a Git clone (`scripts/make_web.py` reads the commit and the tracked page files), Python 3.10 or later, and
  `pip install -e .` at the repo root;
- Chrome, and network access (the page loads Pyodide and xterm.js from jsDelivr);
- an HTTP server: `file://` does not work, because the worker is a module worker.

Build the ROM and the discs (including the source discs from `./makesrcdisc`), build the site, and serve it:

```bash
cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc && ./makesrcdisc && cd ..
python3 scripts/make_web.py
python3 -m http.server -d dist/web
```

Open `http://localhost:8000/` in Chrome (the server prints the port). At power-on the page boots `os.bdd` in drive A and
`utils.bdd` in drive B, and you get the `A>` prompt. Keys typed in the terminal go to the machine like on the console.
*CPU* in the toolbar opens the CPU window (registers, flags, the instruction at PC, *Step* and *Run to*); see
[Web machine](#web-machine-bc64_webpy).

`scripts/make_web.py` packages the bc128 discs and reads the shell's `readstr_loop` from `bdos7.map`.
The drive picker groups the discs into **System** (the release discs), **Source** (the `src*` source discs from
`./makesrcdisc`) and **Work** (`work.bdd`, blanks and uploads). *Upload…* in the picker inserts your own disc image into
the chosen drive: the file must be exactly 262,144 bytes (128 × 16 × 128), it is refused otherwise, and the name is
sanitised to a `.bdd` name, with `-2`, `-3`, … appended when it clashes with a disc already in the session. The upload
is only inserted at a command prompt, like any other disc change, and it lives in the tab. *Download* returns the image
byte for byte.

The page has a teleprinter-paper look: off-white paper, dark ink and the IBM Plex Mono font, which is served from the
site (`src/web/fonts/`, OFL 1.1) and not from a CDN. The terminal always shows 80 columns and fits the window width from
432 px up (below that the page scrolls sideways); the font scales between 8.5 px and 28 px, and the number of visible
lines follows the window height. On narrow
windows (960 px or less) the side panel moves below the paper. A print head follows the cursor, and the paper scrolls
smoothly; both are switched off when the system asks for reduced motion.

Discs can be changed only at a command prompt (shell or monitor). Writes to a disc live in the tab only: *Download* in the
drive panel saves the image, and a reload brings back the factory discs. The reasons are in
[E18](specs/memory/design-decisions.md#e18-media-are-chosen-by-the-host-media_prompts-switches-the-console-prompts) and [E19](specs/memory/design-decisions.md#e19-only-the-keyboard-may-defer-host-input-get_char-raises-needinput-and-the-web-machine-rewinds-the-in) and in
[Web machine](#web-machine-bc64_webpy) above.

Deployment: the `pages` workflow (`.github/workflows/pages.yml`) builds the same site in CI and deploys it to GitHub Pages.
It runs on a pushed `bc64-v*` tag and on `workflow_dispatch` (the dispatched ref is deployed; GitHub offers dispatch only
for workflow files on `master`). It is independent of the `release` workflow: it runs no tests, so a deployed site does not
prove that the release of the same tag passed. The owner sets this up once in the repo settings: Pages source "GitHub
Actions", and the `github-pages` environment admits the `master` branch and `bc64-v*` tags.

## Performance

The emulator is fast where that keeps the source readable; speed gates nothing
([E6](specs/memory/design-decisions.md)). The performance pass of #303 (roadmap step 1.6) rebuilt the CPU inside one
plain Python file, with no new dependency (G10) and no change of what a guest can see. This section describes the design
and then keeps the measurements.

**How the CPU is built (#303).** The reasons are in [E3](specs/memory/design-decisions.md).

- **State.** The registers are plain ints in one list, `cells`, indexed by register number, and the flag bits are one
  int beside them. The objects `cpu.pc`, `cpu.a`, ..., `cpu.regs`, `cpu.f` and `cpu.f.flags` are thin views of those
  ints, for tests, tools, the web machine and the tape recorder; the CPU code does not go through them.
- **`F` has two values.** A condition tests the flag bits. A guest write to `F` (`mov f, ...`, `pop f`) changes only the
  value of `F`, not the bits, and the next flag update replaces `F` with the bits.
- **Decode.** A table of 256 handlers, indexed by the full first byte, is built per CPU from the names and mode bits of
  `bc818x_isa.py`. What the first byte says (register, condition, mode, operation) is worked out when the table is
  built. `cpu.instructions` is the 16-entry view of the active table by high nibble: assigning an entry replaces the
  handler of all 16 first bytes of that nibble, and the feature guard uses this.
- **Fetch.** A handler reads its operand bytes straight from the memory `bytearray`, moves PC once and prefetches the
  next byte into `nextbyte`. A store onto the next instruction keeps its old effect: `mov #pair, r` prefetches before
  its store, so the old byte still runs; `psh`, `cal`, the frame and block forms and floppy DMA prefetch after their
  writes. `bind_memory` selects direct access for the exact types `MemBus` and `BankedMemBus` with a
  64 KB address space. Other buses use adapters. With ROM protection on, stores go through the bus
  while loads and fetches stay direct on both bus types.
- **Binding.** `membus.mem` and `cells` are bound into the handlers when the CPU is built. **Neither may be replaced
  afterwards** (change their contents instead). On `bc128` the bus saves live bank data before refilling
  changed slots in the same window. Only while slots share a bank does the window mirror stores.
- **Loops.** Each run or web slice picks one at its start. The fast loop takes the handlers from the active table, with
  no `debug` test and no step method. The traced loop, used when the trace is on or `run_next_opcode` is replaced,
  calls that method once per instruction. Both share the handlers and the path of the clean stops.
- **Ports.** `IOBus` holds two 16-entry lists of bound methods, one for reading and one for writing. A device with a
  port outside 0-15 is refused when it is added; an empty or out-of-range port raises `KeyError(port)`.

**Boot to `exit` at the reset mapping (#305).** Both profiles halted after 25,403 instructions.
Median wall time for `Bc64.run(1000000)` was 46.3 ms on `bc64+` and 44.5 ms on `bc128`
(seven runs each, alternating which ran first, CPython 3.14.4, load average 0.35 / 0.77 / 1.08
over 1 / 5 / 15 minutes). Each used a fresh copy of the built `os.bdd` and a blank B disc.
The timing excludes ROM loading and measures no bank switches.

**Measured speed before #303** (history).

| Where | Instructions per second | Source |
|---|---|---|
| native CPython, 2026-11-07 | about 130k | `dec csci / or / jmr` loop, before #200 |
| native CPython 3.14, 2026-12-02 | about 0.49 M | headless `basm.bdd` run, 5 M and 20 M instructions in 9.95 s and 40.9 s (after #200) |
| native CPython 3.14, 2026-12-10 | about 0.51 M | boot and `ls` in the spike #263 slice loop |
| Pyodide 314 in Chromium, 2026-12-10 | about 0.25–0.27 M (0.5 × native) | spike #263, see [08-web-console.md](08-web-console.md) |

The [original workload estimates](07-toolchain-design.md#speed) predate the bc8186 rebuild.

**bc64 baseline (#299).** The reference numbers for the later bc64+ steps. Measured on profile `bc64` (bc8183 CPU) on
2026-12-21, CPython 3.14.4, on the #299 working tree before the commit (the bc8183 profile code of T1-T4 included; the
guard costs nothing on a table with no lacking form, so these are the profile-free numbers). The sessions run alone, in
one process, on temp copies of the discs. The shares of the `texted.b` passes and of the link are the session minus a
boot-and-`exit` session on the same discs (the #107 D6 difference method); the seconds are those of the whole session.
Every session finished its work: the boot ended at the end of its input, the `exit` sessions halted, no instruction-limit stop, no `error`, an `ok` per pass, `TEXTED.TOK`, `TEXTED.IR` and
`TEXTED.O` on B, and a `BDOS.PRG` equal to the built `src/bdos/bdos.prg` with its sector count. The check of the sector
count and of the `A>` prompt in the link session was added after the recorded run; that run was not repeated.

| Workload | Guest instructions | Native seconds |
| :--- | ---: | ---: |
| Boot to `A>` | 52,742 | 0.2 |
| `texted.b` compile, BCC | 247,721,574 | 876.1 |
| `texted.b` compile, BCC2 | 43,615,176 | 133.0 |
| `texted.b` compile, BCC3 | 77,529,000 | 242.9 |
| `texted.b` compile, total | 368,865,750 | 1,252.0 |
| `BDOS.SYS` link with BLINK | 42,028,346 | 104.2 |

**bc64+ rebuild (#301).** Guest instructions from `python3 scripts/measurements/baseline.py` on the #301 working tree
(2026-12-28, CPython 3.14.4). The three compile passes and the link exclude a matching boot-and-exit
session. BLINK produced the host's BDOS.SYS bytes and sector count.

**Block copy and fill (#302).** The #302 column gives guest instructions on the freshly built `bc64+` working
tree based on `9f516f1` (2026-12-28, CPython 3.14.4). The same script and session subtraction apply.
Boot to `A>` copies no blocks, so its count stays unchanged. The last column isolates the change since #301.

| Workload | #299 bc64 | #301 bc64+ | #302 bc64+ | Δ vs #301 |
|---|---:|---:|---:|---:|
| Boot to `A>` | 52,742 | 24,349 | 24,349 | 0.00 % |
| `texted.b` compile, BCC | 247,721,574 | 92,627,816 | 89,103,435 | -3.80 % |
| `texted.b` compile, BCC2 | 43,615,176 | 19,808,311 | 19,147,480 | -3.34 % |
| `texted.b` compile, BCC3 | 77,529,000 | 23,035,275 | 21,526,385 | -6.55 % |
| `texted.b` compile, total | 368,865,750 | 135,471,402 | 129,777,300 | -4.20 % |
| `BDOS.SYS` link with BLINK | 42,028,346 | 12,102,977 | 8,106,787 | -33.02 % |

**Frame forms and constant stores (#318).** Guest instructions on bc64+ (2026-12-29).
The delta is against master `df5847e` to exclude #249, #302 and intervening kernel changes.
See [linked sizes and room](06-bcc64.md#linked-images-and-room-318) for the same builds.

| Workload | #301 record | master before #318 | #318 final | Δ instructions | Δ % |
|---|---:|---:|---:|---:|---:|
| Boot to `A>` | 24,349 | 22,519 | 22,099 | -420 | -1.87 % |
| `texted.b` compile, BCC | 92,627,816 | 43,421,310 | 43,217,958 | -203,352 | -0.47 % |
| `texted.b` compile, BCC2 | 19,808,311 | 19,149,277 | 18,802,588 | -346,689 | -1.81 % |
| `texted.b` compile, BCC3 | 23,035,275 | 21,533,178 | 20,804,113 | -729,065 | -3.39 % |
| `texted.b` compile, total | 135,471,402 | 84,103,765 | 82,824,659 | -1,279,106 | -1.52 % |
| `BDOS.SYS` link with BLINK | 12,102,977 | 8,193,783 | 8,034,212 | -159,571 | -1.95 % |

**Frame instructions in the assembly modules (#356).** Net guest instructions on bc64+ (2026-12-30), a clean build of
`origin/master` (`0982d03`) against this change. Each figure is the session minus a boot-and-`exit` session on the same
discs. The B disc of the print sessions is the same for both sides (`utils.bdd` of the reference tree plus the text file `LS.B`);
the commands and the script are in `docs/specs/plans/356-Asm-Modules-Bc8186-Frame-Instructions.sizes.md`. Sizes:
[linked images and room (#356)](06-bcc64.md#linked-images-and-room-356).

| Workload | Before | After | Δ instructions | Δ % |
|---|---:|---:|---:|---:|
| `ls -a b:` | 136,226 | 78,946 | -57,280 | -42.05 % |
| `ls b:` | 122,144 | 73,104 | -49,040 | -40.15 % |
| `cat -c b:ls.b` | 1,572,502 | 1,168,833 | -403,669 | -25.67 % |
| `texted.b` compile, BCC | 43,417,717 | 32,078,694 | -11,339,023 | -26.12 % |
| `texted.b` compile, BCC2 | 18,952,040 | 11,048,392 | -7,903,648 | -41.70 % |
| `texted.b` compile, BCC3 | 20,833,969 | 12,063,921 | -8,770,048 | -42.09 % |
| `texted.b` compile, total | 83,203,726 | 55,191,007 | -28,012,719 | -33.67 % |

The `BDOS.SYS` link with BLINK and BASM on `bdioa.basm` are not compared: their inputs change with this story.

To reproduce #299 use its bc8183 build with `python3 scripts/measurements/baseline.py --machine bc64`.
For #301, #302 or #318 rebuild the corresponding tree with `cd src && ./buildos && ./buildtools && ./buildapps && ./makedisc`, then run
`python3 scripts/measurements/baseline.py` from the repository root on the default `bc128` profile.
The method is in [07-toolchain-design.md](07-toolchain-design.md#appendix-measurements).

**Code sizes against #299.** Each delta compares the same CSV id. `prg/` measures linked files and
`bcc64/` measures flat builds. The #299 columns preserve the CSV snapshot and the separate linked
figures from doc 06 available at the time. In #301 BASM was 409 bytes above the old CSV entry,
but 437 bytes below the linked reference. Both predate the #300 encoder tables.
For the effect of #301 alone see [linked sizes against master](06-bcc64.md#linked-images-and-room-301).

| Program | #299 CSV bytes (kind, row date) | #299 linked reference | #301 CSV bytes | Δ bytes vs #299 CSV |
| :--- | ---: | ---: | ---: | ---: |
| `BDOS.SYS` (`prg/bdos`) | 15,238 (linked, 2026-12-07) | not recorded | 13,788 | -1,450 |
| `BCC` (`bcc64/bcc`) | 21,399 (flat, 2026-12-09) | 21,393 (after #260, 2026-12-09) | 19,805 | -1,594 |
| `BCC2` (`bcc64/bcc2`) | 20,101 (flat, 2026-12-07) | 20,095 | 18,874 | -1,227 |
| `BCC3` (`bcc64/bcc3`) | 20,396 (flat, 2026-12-08) | 20,390 | 18,663 | -1,733 |
| `BLINK` (`bcc64/blink`) | 19,990 (flat, 2026-12-05) | 20,026 (`0x6000`-`0xae39`) | 18,498 | -1,492 |
| `BASM` (`prg/basm`) | 25,606 (linked, 2026-12-05) | 26,452 (since #252) | 26,015 | +409 |
| `BASM2` (`prg/basm2`) | 23,790 (linked, 2026-12-05) | 23,916 (2026-12-08) | 22,583 | -1,207 |
| `TEXTED` (`prg/texted`) | 10,280 (linked, 2026-12-05) | not recorded | 9,558 | -722 |
| `CAT` / `CHA` / `CP` (`prg/`) | 5,020 / 4,442 / 4,659 (linked, 2026-12-05) | not recorded | 4,574 / 4,068 / 4,301 | -446 / -374 / -358 |
| `FORMAT` / `LS` / `RM` (`prg/`) | 7,994 / 4,246 / 4,067 (linked, 2026-12-05 / 2026-12-07 for `rm`) | not recorded | 7,418 / 3,940 / 3,704 | -576 / -306 / -363 |
| `CALC` / `HELLOWORLD` / `THEODORE` (`prg/`) | 3,177 / 524 / 2,003 (linked, 2026-12-05) | not recorded | 2,963 / 469 / 1,850 | -214 / -55 / -153 |

**Emulator performance pass (#303).** The figures of this story compare the emulator of the reference tree
(origin/master at `580a1b2`) with the emulator of the change, on the same guest binaries, so the guest instruction
counts of the two sides must be equal. `python3 scripts/measurements/cpu_digest.py --root TREE` reports the behaviour of
a tree's emulator, and two reports made with the same options must be identical. Make the reference tree in a scratch directory, outside the repository:

```bash
mkdir /tmp/ref && git archive origin/master | tar -x -C /tmp/ref
cd /tmp/ref/src && ./buildos && ./buildtools && ./buildapps && ./makedisc
```

"Before" is that tree as it is. For "after", copy the tree and put only the changed emulator files
(`src/bc64/*.py`, `src/bc64.py`) over the copy. Then, from the repository root:

```bash
python3 scripts/measurements/baseline.py --root /tmp/ref --workload boot --workload link --repeat 3
node scripts/measurements/web_baseline.mjs --root /tmp/ref --workload link --repeat 1
```

- `baseline.py` options: `--root` (a built tree; default this repository), `--workload boot|compile|link`
  (repeatable; default all three) and `--repeat N`. With `--repeat` the table holds every value and the median of
  the seconds and of instructions/s, and the 1-minute load average at the start of each run. Without `--repeat` it
  has the form shown above.
- The seconds are those of the whole session and the guest instructions are net of the boot-and-`exit` session, as
  since #299. Instructions/s is therefore **not** their quotient: it divides the instructions the session
  *executed* (column "Executed instructions") by its seconds.
- `web_baseline.mjs` copies `src/` of the tree into Pyodide and runs this repository's `baseline.py` in a module
  worker in Playwright's Chromium, with the same options (`--timeout MINUTES`, default 60, bounds the run). It
  needs Playwright (global npm folder or `NODE_PATH`) and network access to jsDelivr. The load column says `n/a`
  there; the script prints the host load average at the start and at the end.
- Measure one tree at a time, with no build or test beside it. For a before/after pair, run the two trees in turn
  (`--repeat 1` each), at least three times.

Per-row results:

| Row | Boot instr/s before | Boot instr/s after | Link instr/s before | Link instr/s after | Link ratio | Chrome link s before | Chrome link s after | Load (1 min) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1. Registers as ints in one list | 359,768 | 335,713 | 253,155 | 316,367 | 1.25 | 59.98 | 48.21 | 0.96–1.27 native, 1.67–2.40 Chrome |
| 2. Flag bits as one int | 387,522 | 392,671 | 318,549 | 386,017 | 1.21 | 47.45 | 41.32 | 1.39–5.70 native, 1.10–1.14 Chrome |
| 3. 256-entry decode table | 300,325 | 285,665 | 372,328 | 401,887 | 1.08 | 40.19 | 40.29 | 0.88–3.70 native, 0.94–1.07 Chrome |
| 4. Fetch inlined into the handlers | 542,179 | 866,522 | 501,075 | 1,066,707 | 2.13 | 32.77 | 15.11 | 1.26–6.60 native, 0.99–1.07 Chrome |
| 5. Fast loop without the trace test | 1,032,604 | 614,314 | 1,017,844 | 1,299,797 | 1.28 | 15.77 | 12.45 | 1.17–3.34 native, 1.15–1.18 Chrome |
| 6. Device dispatch by 16-entry lists | 1,073,300 | 796,008 | 1,239,461 | 1,276,878 | 1.03 | 15.91 | 14.16 | 1.39–4.59 native, 1.25–1.28 Chrome |

Row 1: medians of three interleaved native pairs and one Chrome pair (2026-12-28). The boot runs for less than 0.1 s, so its
figures are noise (310,871–390,344 over the six runs); the link is the figure to read.

Row 2: the same measurement (2026-12-28). The load of 5.70 is the first run's, taken just after the row check; the
other processes used under 0.2 CPUs during every native run. The boot figures are noise again (207,956–463,949).

Row 3: medians of five interleaved native pairs and two Chrome pairs (2026-12-28). The first three pairs gave 1.20, but the
runs of one side spread widely, so two pairs were added and all five count. The link ran at 299,377–424,944 before and
332,271–458,878 after, and the ratio of a single pair lies between 0.89 and 1.34: the gain is small and not
well resolved. Chrome shows no measurable change (37.09 and 43.28 s before, 41.04 and 39.53 s after). The boot
figures are noise (222,015–639,427).

Row 4: medians of five interleaved native pairs and one Chrome pair (2026-12-28). The link ran at 465,599–505,960 before and
1,032,845–1,262,446 after, and the ratio of a single pair lies between 2.04 and 2.71. The load of 6.60 is left over from the row
check; the other processes used under 0.1 CPUs during every native run. The row also has the inline flag update of the ALU and a
handler of its own for the frame `mov` with a short offset. The boot figures are noise (330,493–1,362,136).

Row 5: medians of five interleaved native pairs and one Chrome pair (2026-12-28). The link ran at 970,265–1,120,081 before
and 1,131,764–1,468,554 after, and the ratio of a single pair lies between 1.16 and 1.34. The boot figures are noise
(423,912–1,217,949). The `pre_lookup.py` figures of `helloworld` are the same on the reference tree and on this one.
Traced runs did not change measurably: 200,000 instructions of a boot and `ls` session with the trace on ran at a median
36,117 instructions/s before and 33,723 after (four interleaved pairs, 32,770–36,650 and 33,020–38,485, load 1.08–1.15).

Row 6: medians of five interleaved native pairs and one Chrome pair (2026-12-28). The link ran at 929,256–1,315,541 before and 1,052,987–1,387,825 after, and the ratio of a single pair lies between 0.85 and 1.49: the change is not resolved above the noise, as expected for a row that changes only the port dispatch. The Chrome pair ran at 513,332 before and 576,591 after instructions/s (15.91 s and 14.16 s), a single pair with 1.05 and 1.09 CPUs of foreign load. The boot figures are noise (616,399–1,393,234 before, 599,143–1,517,072 after, under 0.1 s per run). The guest instruction counts are equal on both sides.

Rows 1–4 together, against the reference tree (three interleaved native pairs, 2026-12-28, load 0.76–0.91): the link went from
307,731 to 1,180,266 instructions/s (medians), 3.84 times as fast (3.68–4.05 for a single pair).

Rows 3 and 6 are within the noise of this host: neither shows a resolved gain or loss. The issue expected a large gain
for traced runs from row 5; there is **no measurable one** (row 5 above).

**Behaviour.** The final comparison of `cpu_digest.py` reports was run on the final CPU code, on the branch with master
merged, against `4902d22`: seed 303304, 131,072 random programs and both real sessions (`calc`, and the first 2 M
instructions of `bcc b:texted`); 0 of 131,074 lines differ.

**Result of the story.**

Median wall seconds of the whole session, measured on 2026-12-28 and 2026-12-29 (before = `580a1b2`, after = the
emulator of commit `7cf5051`, as first finished). The guest instructions are equal before and after in every run.
Later review fixes changed `bc818x_cpu.py` (unlimited runs, single reads on foreign buses, a mask on `SS`, inline stack
checks), and the table was not repeated on the final code. On alternating 200,000-instruction slices of the
`texted.b` compile, in both orders, the final code ran at 1.05 and 1.02 times the speed of `7cf5051`, while `7cf5051`
against itself gave 1.05: no measurable difference.

| Workload | Guest instructions | Native s before | Native s after | Native ratio | Chrome s before | Chrome s after | Chrome ratio |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `texted.b` compile, BCC | 43,578,863 | 165.99 | 34.27 | 4.84 | 371.57 | 76.47 | 4.9 |
| `texted.b` compile, BCC2 | 19,147,480 | 68.71 | 15.04 | 4.57 | 152.01 | 28.80 | 5.3 |
| `texted.b` compile, BCC3 | 21,526,385 | 81.06 | 17.43 | 4.65 | 164.36 | 24.36 | 6.7 |
| `texted.b` compile, total | 84,252,728 | 315.76 | 66.75 | 4.73 | 664.27 | 129.62 | 5.1 |
| `BDOS.SYS` link with BLINK | 8,106,787 | 32.89 | 6.35 | 5.18 | 60.45 | 13.78 | 4.4 |
| Boot to `A>` | 24,349 | 0.10 | 0.03 | 3.65 | 0.24 | 0.07 | 3.8 |

The boot takes under 0.3 s, so its two ratios (of the median instructions/s) are noise, not results.

**Against the 5–10× stretch goal:** natively the link (5.18×) just reaches the low end and the compile (4.73×) just
misses it. In Chrome the compile is at 5.1× and the link at 4.4×.

**The Chrome compile figure is much less certain than the native one:** its ratio per pair is 4.8, 4.0 and 9.5
(pairs 1, 2 and 2b; the link's four pairs give 4.26–4.77). The host was suspended for about 12 hours during the "before"
run of pair 2 (wall time 42,731 s). The timings taken in the browser do not contain that time. Its compile total, BCC,
BCC2, link and boot times lie between those of the other "before" runs; its BCC3 time (140.69 s) is the lowest of the
three (the others: 164.36 and 211.32 s). The run is kept, and an extra pair (2b) was run. Leaving pair 2 out would give a higher compile ratio,
6.8× (link 4.5×); that is not the result reported here.

**Runs and conditions.** Natively two runs per side of the compile and three of the link and the boot; in Chrome three
of the compile and four of the link and the boot. One run at a time, before and after interleaved. CPython 3.14.4
natively; Chromium 153.0.8010.12 with Pyodide 314.0.8 (Python 3.14.2). The 1-minute load average was 1.00–1.10 at the
native runs except the first "before" boot and compile (5.20), and 1.00–1.78 at the start and end of the Chrome runs.
Spread (lowest–highest seconds):

| Workload | Native before | Native after | Chrome before | Chrome after |
| :--- | ---: | ---: | ---: | ---: |
| `texted.b` compile, BCC | 154.49–177.48 | 33.83–34.72 | 320.70–402.50 | 47.55–90.57 |
| `texted.b` compile, BCC2 | 64.98–72.44 | 13.07–17.01 | 140.65–262.01 | 21.03–37.73 |
| `texted.b` compile, BCC3 | 74.88–87.25 | 16.20–18.66 | 140.69–211.32 | 23.42–38.42 |
| `texted.b` compile, total | 294.35–337.18 | 65.57–67.93 | 625.70–875.84 | 92.00–166.73 |
| `BDOS.SYS` link with BLINK | 27.52–33.39 | 5.89–6.93 | 43.16–75.69 | 9.05–17.36 |
| Boot to `A>` | 0.07–0.11 | 0.02–0.05 | 0.13–0.27 | 0.04–0.09 |

**Where the time goes** (profile of `7cf5051`).

`cProfile` of the link and of the compile (12.7 and 126.6 s under the profiler). The profiler adds its cost to
every call, so it inflates small functions and the loop that calls them: read the shares as a ranking, not as times.

| Own time | Link | Compile |
| :--- | ---: | ---: |
| the fast loop itself (`run_fast`: dispatch, the `kill` test) | 30 % | 30 % |
| the 16-bit ALU on pairs (`clc16`, its operations, `get_addr`) | 21 % | 21 % |
| `cal`, `ret`, `psh`, `pop` | 19 % | 21 % |
| the `mov` handlers, the frame `mov` included | 15 % | 15 % |
| everything else (8-bit ALU, jumps, devices, loading) | 15 % | 12 % |

What is left is one Python call per instruction and, on the 16-bit ALU, several.

**Tracing and debugging ideas** (not scheduled): a ring buffer of the last N instructions dumped on an exception or
`KIL` instead of the all-or-nothing `cpudebug.log`; trace filters (address range, a `cal` to a label); labels from the
`.map` files in traces; breakpoints, single-step and memory dumps (single-step and run to an address exist in the CPU window of
the web console, #271; the other web console tool windows, #272 and #273, are the planned form of the rest); the disassembler #178.

**Web console CPU window (#271).** The stop address has its own run loop, so with the window closed the web machine runs the
unchanged fast loop. Measured in Chrome on 2026-12-29 (Playwright, ten `ls` pasted at `A>`, 12 alternating pairs, window never
opened): median 800,627 instructions/s on the site of `df5847e` and 801,600 on this branch, ratio 1.001; the spread of the
base was 6.2 % (IQR/median), so the limit used was 0.938.

**When to revisit:** when the e2e tiers or the web console become too slow to be practical, or when a next CPU
generation adds work per instruction (a display device, timers). The bc64-2 analysis
([analysis/02-emulator.md](analysis/02-emulator.md)) holds the further proposals, among them speed control.

## Known quirks

Each quirk has an issue. Where the fix is decided, a test in `src/bc64/` asserts the
correct behaviour and is marked `expectedFailure`, so it reports as an expected failure
until the fix lands. Where the behaviour is still undecided, a test pins today's behaviour
and names the issue.

No emulator quirk is open. The assembler's are in [02-assembler.md](02-assembler.md).

Stated limit of the memory stop (#63, [E20](specs/memory/design-decisions.md)): the bus fault is found inside the access, so the stop cannot
rewind the instruction. Earlier effects of the same instruction stay: `psh pc` leaves its push tag at `SS:SI - 1`
(`SS:SI` and PC are not moved), and `mov #pair, pc` stops with PC on the next instruction. The two cases are the
only ones reachable on the 64 KB machine; the stack and EXT stops above keep their "nothing changed" guarantee.

Stated limit of the bc8183 stop (#215, D-10): it knows the pair numbers `2`, `3`, `6` and `7` and the register
numbers that are read as a register. A `jmp t, r` that is not taken with `2` or `3` in its field does not stop (a
protected test relies on it). A stop never changes memory or registers, only
the PC and the halt; `POP` puts `ss:si` back first.
